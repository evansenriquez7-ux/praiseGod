"""
Mutation harness — verify the verifier (pgen_hardening.md Phase 4).

The validation harness is the only thing standing between a broken generator and
production. Phase 4 exists because a harness that passes proves nothing until you
have proved it can *fail*: "Prove the harness catches bugs by planting them."

Prior sessions recorded Phase 4 as done with no runnable artifact — the claim was
inherited as prose, which is exactly what Ground Rule 1 forbids ("You do not get
to decide a check passed"). This module makes the claim re-executable.

Each mutation is a surgical find/replace against real pipeline source. For each:
apply it, run the validator that is supposed to notice, assert a non-zero exit,
and restore the file in a `finally` so an interrupted run cannot leave the tree
dirty. A mutation that survives is a hole in the harness, reported as such.

Usage:
    python -m tests.mutation_harness                  # all mutations
    python -m tests.mutation_harness --only leaky_window
    python -m tests.mutation_harness --list

Exit code 0 iff every mutation was detected.

WHAT A RUN LEAVES BEHIND (2026-09-12)
-------------------------------------
Until this date a run of this table left nothing on disk, so §8 could only count
mutations that had been WRITTEN, never mutations that had been RUN. `validate_coverage`'s
own docstring named that hole: a mutation that SURVIVED, or that this runner refused to
score as INVALID, still marked its label proven.

Every executed mutation now writes a machine-readable proof record to
`validation_reports/mutation_proofs/<name>.json` — baseline and planted exit statuses,
which expected markers were actually observed, the paths it edited, and three digests
binding it to the mutation definition and the working-tree bytes it ran against. §8 reads
those records instead of `Mutation.asserts`. See
`backend/app/practice_gen/validation/mutation_proof.py` for the schema and the verifier.

A proof is published only AFTER the tree is restored and the input digest is confirmed
unchanged, and the write is atomic, so an interrupted run leaves a rejected `.json.tmp`
rather than a half-record that reads as current.

`run_all` CONSUMES proofs and never invokes this module: a gate that can regenerate its
own evidence is not a gate.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.app.practice_gen.validation import mutation_proof  # noqa: E402

# Every subprocess runs the harness the same way CI does, from the repo root.
_ENV_PREFIX = [sys.executable, "-m"]


@dataclass
class Mutation:
    """One planted bug plus the command expected to catch it."""

    name: str
    description: str
    # file -> (exact text to find, replacement). All edits are applied together
    # and reverted together.
    edits: Dict[str, Tuple[str, str]]
    # Validator invocation (module path + args) expected to exit non-zero.
    command: List[str]
    # The spec check that should do the catching (for the report table).
    expected_check: str
    # Substrings that, if present in the output, confirm the failure points at
    # the planted bug rather than at unrelated noise. Empty = exit code only.
    # The assertion label(s) this mutation proves, e.g. ["empty_execution_matrix"].
    # `expected_check` is free text for humans; this is the machine-checkable link that
    # lets §8 state which assertions are proven. Without it "17 of 24 checks proven"
    # counts a REF as proven when one of its sub-assertions is -- and validate_matrix
    # alone emits 26 distinct assertion labels behind ~11 refs.
    asserts: List[str] = field(default_factory=list)
    expect_output_contains: List[str] = field(default_factory=list)
    # Substrings the *unmutated* tree must NOT already produce. The unmutated command
    # must also exit zero; markers make the diagnostic more precise but never excuse a
    # red baseline (Scaling Mandate 5).
    #
    # A marker containing " && " means "all of these parts on ONE line". A bare
    # substring is too coarse once several checks report on the same capability:
    # §6F's UNATTESTED finding names `count_forward_from_a_given_number`, which made
    # §6D's mutation undetectable-by-baseline even though §6D itself was working fine.
    # The conjunction restores the discrimination without loosening the guard.
    baseline_must_not_contain: List[str] = field(default_factory=list)
    # Some mutations cannot be written as a literal find/replace: a templated
    # review has to be planted across several report files whose prose differs
    # per node. Such a mutation supplies a callable that performs the edits and
    # returns {path: original_text} for the same `finally` restore.
    apply_fn: Optional[Callable[[], Dict[Path, str]]] = None




def _plant_vocab_leak(term: str) -> Dict[Path, str]:
    """
    Append a NOT_YET_KNOWN term to the stem fmt_mcq actually emits.

    The previous form of this mutation set `ctx.question_text` at the top of
    `format_mcq` and was a silent no-op for however long fmt_mcq has looked like
    this: the pure branch rebuilds the stem from `_build_pure_question(ctx)` and
    never reads that field, so the planted term was discarded before it could reach
    §1D. `validate_matrix --node mat_g1_na_q1_7` exited 0 with the bug applied, the
    mutation was scored as SURVIVED, and the vocabulary gate -- Content Rule 1 --
    had therefore never been demonstrated to work at all.

    Both branches are patched, and a missing anchor raises rather than skipping. A
    mutation that can quietly stop landing is worse than no mutation: it reports a
    hole in the harness that is really a hole in the test, and it hides whichever
    one is real.
    """
    path = REPO_ROOT / "backend/app/practice_gen/formatters/textual/fmt_mcq.py"
    text = path.read_text(encoding="utf-8")
    anchors = {
        # pure branch -- rebuilt from the DNA, so the term must be appended after the build
        "        question_text = _build_pure_question(ctx)\n":
            f"        question_text = _build_pure_question(ctx) + ' Use {term} to check.'\n",
        # word_problem branch -- carries ctx.question_text through
        "        question_text = ctx.question_text\n":
            f"        question_text = (ctx.question_text or '') + ' Use {term} to check.'\n",
    }
    mutated = text
    for anchor, replacement in anchors.items():
        if mutated.count(anchor) != 1:
            raise ValueError(
                f"mutation 'vocab_leak': anchor {anchor.strip()!r} matched "
                f"{mutated.count(anchor)} times in fmt_mcq.py, expected exactly 1. The "
                f"formatter moved; repoint the mutation at the line that actually "
                f"reaches FormattedProblem.question_text and re-prove §1D. Do NOT drop "
                f"the anchor -- an unlanded mutation scores SURVIVED and reads as a "
                f"broken vocabulary gate."
            )
        mutated = mutated.replace(anchor, replacement)
    path.write_text(mutated, encoding="utf-8")
    return {path: text}


def _plant_silent_substitution() -> Dict[Path, str]:
    """
    Disable BOTH redundant gates that refuse an unsupported variant/formatter pair.

    There are two, and they are genuinely redundant: `adapter.py` raises directly,
    and `orchestrator.py` marks the DNA incompatible, which surfaces as a raise from
    its forced-DNA check. Patching either one alone leaves the other refusing, `run()`
    still raises ValueError, and §1C-reverse -- which asks only "did requesting an
    excluded variant raise?" -- correctly sees a refusal and reports nothing. The
    mutation then scores SURVIVED and reads as a broken check when the check is fine.

    That is what happened here for as long as this mutation has existed. It patched
    only the orchestrator, on the theory that adapter's raise was "redundant" -- true,
    but redundancy is exactly why one-sided patching proves nothing.

    It was also pointed at mat_g1_na_q1_7, which does not execute §1C-reverse at all:
    the check only runs when a DNA has variant values its formatter excludes, and that
    node has none. A mutation aimed at a check the node never runs cannot be caught.
    mat_g1_na_q1_0 executes both §1C-reverse and §4.
    """
    targets = {
        REPO_ROOT / "backend/app/practice_gen/adapter.py": (
            "            if not is_variant_supported(dna_name, formatter, var_name, var_value):\n"
            "                raise ValueError(\n"
            "                    f\"generate_problem: variant {var_name}='{var_value}' is not supported \"\n"
            "                    f\"by formatter '{formatter}' for DNA '{dna_name}'.\"\n"
            "                )\n",
            "            pass  # planted mutation: silent substitution\n",
        ),
        REPO_ROOT / "backend/app/services/orchestrator.py": (
            "                        if not is_variant_supported(d, formatter, var_name, var_val):\n"
            "                            dna_compatible = False\n"
            "                            break\n",
            "                        pass  # planted mutation: silent substitution\n",
        ),
    }
    originals: Dict[Path, str] = {}
    for path, (anchor, replacement) in targets.items():
        text = path.read_text(encoding="utf-8")
        if text.count(anchor) != 1:
            for done, original in originals.items():
                _write_back(done, original)
            raise ValueError(
                f"mutation 'silent_substitution': anchor matched {text.count(anchor)} times "
                f"in {path.name}, expected exactly 1. BOTH gates must be disabled together or "
                f"the surviving one refuses and the mutation proves nothing. Repoint it; do "
                f"not drop the file."
            )
        originals[path] = text
        path.write_text(text.replace(anchor, replacement), encoding="utf-8")
    return originals


def _plant_prerequisite_vocab_loss() -> Dict[Path, str]:
    """Remove one predecessor term from an explicit KG edge's successor."""
    path = REPO_ROOT / "data/knowledge_graph_g1_3.json"
    original = path.read_text(encoding="utf-8")
    graph = json.loads(original)
    nodes = graph.get("nodes", {})
    for successor_id, successor in nodes.items():
        successor_vocab = successor.get("cumulative_vocab", [])
        for predecessor_id in successor.get("prior_node_ids", []):
            predecessor = nodes.get(predecessor_id)
            if predecessor is None:
                continue
            required = set(predecessor.get("cumulative_vocab", [])) | set(
                predecessor.get("student_vocab", [])
            )
            removable = sorted(required & set(successor_vocab))
            if not removable:
                continue
            term = removable[0]
            successor["cumulative_vocab"] = [
                value for value in successor_vocab if value != term
            ]
            path.write_text(json.dumps(graph, indent=2) + "\n", encoding="utf-8")
            return {path: original}
    raise ValueError(
        "mutation 'prerequisite_edge_loses_vocab': no explicit prior_node_ids edge "
        "with inherited vocabulary was found; the generated graph shape changed"
    )


# ---------------------------------------------------------------------------------
# §5 plants (2026-09-10).
#
# §5 declared six assertions and exactly ONE (`judgment_rationale_skeleton_5`) had a
# mutation, so five could have been silently broken and the 696 findings on the tree
# would have looked identical either way. Every plant below lands in a review JSON under
# validation_reports/judgment/, because that is what §5 READS -- the lesson §6 paid for
# on 2026-09-09, when a plant plausibly placed in the source survived because
# `get_node_info` reads a build artifact instead.
#
# Each plant LOCATES its target by re-rendering rather than naming a node, so it cannot
# quietly stop landing when the tree moves (a mutation that does not land scores
# SURVIVED and reads as a broken gate). A precondition it cannot satisfy raises.
# ---------------------------------------------------------------------------------








# A capability id no node's `requires` names. `draw_lines` held exactly this shape on
# disk until 2026-09-10 -- a live registration orphaned by a rename -- so re-adding it
# reproduces the real defect rather than an invented one.
_ORPHAN_PROVIDER = "draw_lines"

# A node whose generated record carries a `cumulative_concepts` list to drift. The real
# drift found on 2026-09-10 spanned 18 nodes; one is enough to prove the comparison.
_STALE_GRAPH_NODE = "mat_g1_na_q3_6"

# A node whose `requires_ignore` the plant appends to. Pinned rather than scanned so the
# marker names one node and the baseline guard can discriminate.
_IGNORE_LOCK_NODE = "mat_g1_na_q1_2"

# The visual type whose React component the frontend-contract plant adds a read to.
# GridArea renders on real student-path seeds across several nodes, so a newly required
# key is actually reached by §9's sampling rather than sitting in an unrendered branch.
_FRONTEND_PLANT_KEY = "planted_contract_key"

# The three §6F fixtures below are PINNED to named nodes, not scanned for, and each
# raises loudly if its node stops satisfying the precondition. §6F's queue is red (220
# findings), so a scanned plant would land on a record that is already reported and the
# run would score INVALID on the baseline guard -- see Scaling Mandate 5. Every marker
# is a "<node> && <message>" conjunction for the same reason.
# Was mat_g2_na_q2_8 until 2026-09-10. The §5b alphabetic-pattern work shifted that
# node's rng stream, so its record went STALE ON THE STEM and §6F's stem branch fired
# before the option comparison could be reached -- the plant stopped reaching the code
# the validator runs, and the full-table run scored it SURVIVED while the check itself
# was fine (Scaling Mandate 2, second cause). `_require_fresh_sample` below now turns
# that into a loud, named failure instead of a silent survival. Repointed to a data
# node, whose content no current content work touches.
_ATTEST_UNADJUDICABLE_NODE = "mat_g2_na_q3_8"   # clean record, true_false on every seed




















# ---------------------------------------------------------------------------------
# §6 Phase 2 plants (2026-09-10).
# ---------------------------------------------------------------------------------









# ---------------------------------------------------------------------------------
# §17 stem review gate plants (batch H4, owner rulings 24/44; 2026-10-13). They plant into the
# hand-written fixture records in tests/stem_review_fixtures/ (inside the proof digest, written
# by tests/stem_review_fixture.py), never into a judge's record, and keep each record internally
# consistent unless the edit itself is the defect: a reply rewritten with its digest recomputed
# is a COHERENT record whose content is the defect (a FAIL, a fabricated quote), so the check
# that should fire is the content check, not the tamper check.
# ---------------------------------------------------------------------------------
_STEM_FIXTURES = REPO_ROOT / "tests" / "stem_review_fixtures"


def _stem_fixture(lc: str, role: str) -> Path:
    path = _STEM_FIXTURES / lc / f"fixture-{lc}-{role}.json"
    if not path.exists():
        raise FileNotFoundError(f"§17 fixture {path} is missing: run tests/stem_review_fixture.py")
    return path


def _plant_stem_reply(lc: str, role: str, change, recompute_digest: bool = True,
                      record_change=None) -> Dict[Path, str]:
    """Rewrite one fixture record's raw reply (and, unless told otherwise, its digest)."""
    import hashlib
    path = _stem_fixture(lc, role)
    text = path.read_text(encoding="utf-8")
    rec = json.loads(text)
    if change is not None:
        reply = json.loads(rec["raw_reply"])
        change(reply)
        rec["raw_reply"] = json.dumps(reply, ensure_ascii=False)
        if recompute_digest:
            rec["raw_reply_digest"] = hashlib.sha256(rec["raw_reply"].encode("utf-8")).hexdigest()
    if record_change is not None:
        record_change(rec)
    path.write_text(json.dumps(rec, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return {path: text}


def _remove_stem_records(lc: str, roles) -> Dict[Path, str]:
    """Delete fixture records (restored by the harness's normal write-back)."""
    originals = {}
    for role in roles:
        path = _stem_fixture(lc, role)
        originals[path] = path.read_text(encoding="utf-8")
    for path in originals:
        path.unlink()
    return originals


MUTATIONS: List[Mutation] = [
    Mutation(
        name="node_loses_all_dna_mappings",
        asserts=["NODE_TO_DNA_presence"],
        description=(
            "Delete every DNA mapping for one still-registered node. The matrix must fail "
            "that node by name before a new grade can silently contribute zero checks."
        ),
        edits={
            "backend/app/practice_gen/registry.py": (
                '    "mat_g1_na_q1_0": ["counting"],\n',
                '    # planted mutation: registered node has no DNA mapping\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_matrix", "--node", "mat_g1_na_q1_0"],
        expected_check="§1 matrix prerequisite (every registered node has a DNA mapping)",
        expect_output_contains=["NODE_TO_DNA_presence", "mat_g1_na_q1_0"],
        baseline_must_not_contain=["NODE_TO_DNA_presence"],
    ),
    Mutation(
        name="mapped_dna_module_cannot_import",
        asserts=["import_dna"],
        description=(
            "Point a live node's mapped DNA at an absent module. The per-node matrix must "
            "record the import failure instead of treating that DNA as having no obligations."
        ),
        edits={
            "backend/app/practice_gen/validation/_manifest.py": (
                '    "counting":            "backend.app.practice_gen.dna.na.counting",\n',
                '    "counting":            "backend.app.practice_gen.dna.na.planted_absent",\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_matrix", "--node", "mat_g1_na_q1_0"],
        expected_check="§1 matrix prerequisite (a mapped DNA must import)",
        expect_output_contains=["import_dna", "planted_absent"],
        baseline_must_not_contain=["import_dna"],
    ),
    Mutation(
        name="matrix_worker_crash_escapes",
        asserts=["worker_crash"],
        description=(
            "Disable the process-worker exception boundary. A node-level crash would then "
            "escape without the worker_crash label and can strand the parent pool."
        ),
        edits={
            "backend/app/practice_gen/validation/validate_matrix.py": (
                "    except Exception as exc:\n"
                "        return node_id, [{\"dna\": \"unknown\", \"formatter\": \"unknown\", \"check\": \"worker_crash\",\n",
                "    except () as exc:  # planted mutation: worker crash escapes unnamed\n"
                "        return node_id, [{\"dna\": \"unknown\", \"formatter\": \"unknown\", \"check\": \"worker_crash\",\n",
            )
        },
        command=["pytest", "tests/unit/test_stage_ledger.py::TestCrashIsolationEndToEnd::test_worker_converts_an_unexpected_node_crash_to_a_named_result", "-q"],
        expected_check="the matrix process worker converts crashes to named failures",
        expect_output_contains=["test_worker_converts_an_unexpected_node_crash_to_a_named_result", "failed"],
        baseline_must_not_contain=["test_worker_converts_an_unexpected_node_crash_to_a_named_result && failed"],
    ),
    Mutation(
        name="red_mutation_baseline_accepted",
        asserts=["mutation_proof_integrity_8"],
        description=(
            "Accept a nonzero unmutated command when its chosen marker is absent. A red "
            "control can change or bypass the planted path, so Mandate 5 makes it unscorable."
        ),
        edits={
            "tests/mutation_harness.py": (
                "    if base_code != 0 or already:\n",
                "    if already:  # planted mutation: any unrelated red baseline is accepted\n",
            )
        },
        command=["pytest", "tests/unit/test_mutation_runner.py::test_red_baseline_is_invalid_before_any_plant", "-q"],
        expected_check="§8 proof integrity (every mutation starts from an exit-zero control)",
        expect_output_contains=["test_red_baseline_is_invalid_before_any_plant", "failed"],
        baseline_must_not_contain=["test_red_baseline_is_invalid_before_any_plant && failed"],
    ),
    Mutation(
        name="closed_row_closes_with_empty_progress",
        asserts=["hardening_closure_evidenced"],
        description=(
            "Empty the `progress` of the first closed H-row as the documented command loads "
            "the real ledger -- the state of H-01, H-02, H-03, H-07 and H-10 until 2026-10-21, "
            "all five PASS (owner ruling 62). Planted on the load path in "
            "tests/hardening_status.py rather than into hardening_status.json: the ledger is "
            "outside the input digest (every lock claim edits it), so a plant there would be "
            "DETECTED but not Phase-1 admissible."
        ),
        edits={
            "tests/hardening_status.py": (
                "    with LEDGER.open(encoding=\"utf-8\") as fh:\n"
                "        return json.load(fh)\n",
                "    with LEDGER.open(encoding=\"utf-8\") as fh:\n"
                "        doc = json.load(fh)\n"
                "    # planted mutation: the first closed row's progress emptied\n"
                "    next(r for r in doc[\"rows\"] if r[\"status\"] == \"closed\")[\"progress\"] = \"\"\n"
                "    return doc\n",
            )
        },
        command=["tests.hardening_status"],
        expected_check="a closed H-row carries per-check evidence in `progress` (ruling 62)",
        expect_output_contains=["FAIL hardening_status",
                                "'progress' is empty (hardening_closure_evidenced"],
        baseline_must_not_contain=["hardening_closure_evidenced"],
    ),
    Mutation(
        name="tree_state_certifies_a_stale_tree",
        asserts=["tree_state_certification"],
        description=(
            "Make the artifact digest comparison vacuous, so every receipt reads as current "
            "whatever it records. `tree_state.py` would then report CERTIFIED on a tree "
            "whose four artifact families describe different bytes -- and CERTIFIED is the "
            "verdict that tells the next session to skip a ~3.4h re-proof chain. Planted at "
            "the comparison itself rather than at the state machine, because the state "
            "machine is only as good as the freshness it is handed."
        ),
        edits={
            "tests/tree_state.py": (
                "            elif recorded == live_digest:\n",
                "            elif True:  # planted mutation: any recorded digest reads fresh\n",
            )
        },
        command=["pytest", "tests/unit/test_tree_state.py::test_one_stale_family_forbids_certified", "-q"],
        expected_check="tree_state cannot report `certified` on a stale tree (H-10)",
        expect_output_contains=["test_one_stale_family_forbids_certified", "failed"],
        baseline_must_not_contain=["test_one_stale_family_forbids_certified && failed"],
    ),
    Mutation(
        name="scalar_probe_generation_crashes",
        asserts=["generate_scalar"],
        description=(
            "Crash one continuous-axis probe before generation. The matrix must name the "
            "scalar and seed instead of comparing a smaller surviving sample."
        ),
        edits={
            "backend/app/practice_gen/pipeline.py": (
                "    problem = PracticeOrchestrator.generate_problem(\n",
                "    if node_id == 'mat_g1_na_q1_7' and difficulty_profile == {'max_sum': 0.25}:\n"
                "        raise RuntimeError(f'planted scalar probe crash seed={seed}')\n"
                "    problem = PracticeOrchestrator.generate_problem(\n",
            )
        },
        command=["backend.app.practice_gen.validation.validate_matrix", "--node", "mat_g1_na_q1_7"],
        expected_check="§1A/§1B scalar probe failures are named with their seed",
        expect_output_contains=["generate_scalar_0.25", "planted scalar probe crash", "seed="],
        baseline_must_not_contain=["generate_scalar_0.25"],
    ),
    Mutation(
        name="maximum_reach_probe_crashes",
        asserts=["reach_generation"],
        description=(
            "Crash the separate maximum-reach profile while ordinary scalar generation "
            "still passes. The matrix must not turn the missing reach samples into silence."
        ),
        edits={
            "backend/app/practice_gen/pipeline.py": (
                "    problem = PracticeOrchestrator.generate_problem(\n",
                "    if node_id == 'mat_g1_na_q1_7' and difficulty_profile == "
                "{'max_sum': 1.0, 'number_difficulty': 1.0}:\n"
                "        raise RuntimeError(f'planted reach probe crash seed={seed}')\n"
                "    problem = PracticeOrchestrator.generate_problem(\n",
            )
        },
        command=["backend.app.practice_gen.validation.validate_matrix", "--node", "mat_g1_na_q1_7"],
        expected_check="§1A-reach generation failures are named with their seed",
        expect_output_contains=["reach_generation_max_sum", "planted reach probe crash", "seed="],
        baseline_must_not_contain=["reach_generation_max_sum"],
    ),
    Mutation(
        name="formatted_interest_generation_crashes",
        asserts=["interest_theme_generation"],
        description=(
            "Crash one themed formatted generation after the ordinary reference succeeds. "
            "The matrix must report the missing theme comparison rather than pass vacuously."
        ),
        edits={
            "backend/app/practice_gen/pipeline.py": (
                "    problem = PracticeOrchestrator.generate_problem(\n",
                "    if node_id == 'mat_g1_na_q1_7' and student_interest == 'animals':\n"
                "        raise RuntimeError(f'planted themed generation crash seed={seed}')\n"
                "    problem = PracticeOrchestrator.generate_problem(\n",
            )
        },
        command=["backend.app.practice_gen.validation.validate_matrix", "--node", "mat_g1_na_q1_7"],
        expected_check="§1E every requested comparison theme generates",
        expect_output_contains=["interest_theme_generation", "planted themed generation crash", "seed="],
        baseline_must_not_contain=["interest_theme_generation"],
    ),
    Mutation(
        name="formatted_interest_changes_answer",
        asserts=["interest_invariance_formatted"],
        description=(
            "Change the final numeric answer only for one interest theme. The formatted "
            "matrix path must compare mathematical meaning after theming, not metadata."
        ),
        edits={
            "backend/app/practice_gen/pipeline.py": (
                "    result = problem.model_dump()\n"
                "    return result\n",
                "    if node_id == 'mat_g1_na_q1_7' and student_interest == 'animals':\n"
                "        problem.correct_answer += 1  # planted mutation: theme changes math\n"
                "    result = problem.model_dump()\n"
                "    return result\n",
            )
        },
        command=["backend.app.practice_gen.validation.validate_matrix", "--node", "mat_g1_na_q1_7"],
        expected_check="§1E formatted interest changes context but not the answer",
        expect_output_contains=["interest_invariance_formatted", "correct answer changed"],
        baseline_must_not_contain=["interest_invariance_formatted"],
    ),
    Mutation(
        name="minimum_scalar_echo_drifts",
        asserts=["scalar_exactness_0.0"],
        description=(
            "Return a different governed ceiling at scalar 0.0 while generation succeeds. "
            "The lower boundary must be checked exactly, not only for containment."
        ),
        edits={
            "backend/app/practice_gen/pipeline.py": (
                "    result = problem.model_dump()\n"
                "    return result\n",
                "    result = problem.model_dump()\n"
                "    if node_id == 'mat_g1_na_q1_7' and difficulty_profile == {'max_sum': 0.0}:\n"
                "        result['difficulty_profile']['max_sum'] = 1\n"
                "    return result\n",
            )
        },
        command=["backend.app.practice_gen.validation.validate_matrix", "--node", "mat_g1_na_q1_7"],
        expected_check="§1A scalar 0.0 maps exactly to the curriculum floor",
        expect_output_contains=["scalar_exactness_0.0_max_sum", "minimum window ceiling"],
        baseline_must_not_contain=["scalar_exactness_0.0_max_sum"],
    ),
    Mutation(
        name="maximum_scalar_echo_exceeds_bound",
        asserts=["scalar_exactness_1.0_exceed"],
        description=(
            "Return a governed ceiling above the competency maximum at scalar 1.0. The "
            "upper guard must reject an overshoot even if generated operands stayed valid."
        ),
        edits={
            "backend/app/practice_gen/pipeline.py": (
                "    result = problem.model_dump()\n"
                "    return result\n",
                "    result = problem.model_dump()\n"
                "    if node_id == 'mat_g1_na_q1_7' and difficulty_profile == {'max_sum': 1.0}:\n"
                "        result['difficulty_profile']['max_sum'] = 21\n"
                "    return result\n",
            )
        },
        command=["backend.app.practice_gen.validation.validate_matrix", "--node", "mat_g1_na_q1_7"],
        expected_check="§1A scalar 1.0 never exceeds the competency maximum",
        expect_output_contains=["scalar_exactness_1.0_exceed_max_sum", "exceeds competency maximum"],
        baseline_must_not_contain=["scalar_exactness_1.0_exceed_max_sum"],
    ),
    Mutation(
        name="generated_operand_exceeds_ceiling",
        asserts=["value_containment"],
        description=(
            "Place an operand above the supplied maximum while leaving the echoed profile "
            "unchanged. This distinguishes real payload containment from scalar mapping."
        ),
        edits={
            "backend/app/practice_gen/pipeline.py": (
                "    result = problem.model_dump()\n"
                "    return result\n",
                "    result = problem.model_dump()\n"
                "    if node_id == 'mat_g1_na_q1_7' and difficulty_profile == {'max_sum': 1.0}:\n"
                "        result['given_values']['a'] = 21\n"
                "    return result\n",
            )
        },
        command=["backend.app.practice_gen.validation.validate_matrix", "--node", "mat_g1_na_q1_7"],
        expected_check="§1B generated numeric payload values stay within the supplied cap",
        expect_output_contains=["value_containment_max_sum", "given_values.a=21"],
        baseline_must_not_contain=["value_containment_max_sum"],
    ),
    Mutation(
        name="maximum_reach_is_artificially_capped",
        asserts=["value_reaches_max"],
        description=(
            "Force the independent number-difficulty control to its minimum only during "
            "the max-reach probe. Items remain valid and contained but never approach the "
            "competency ceiling."
        ),
        edits={
            "backend/app/practice_gen/pipeline.py": (
                "    problem = PracticeOrchestrator.generate_problem(\n",
                "    if node_id == 'mat_g1_na_q1_7' and difficulty_profile == "
                "{'max_sum': 1.0, 'number_difficulty': 1.0}:\n"
                "        difficulty_profile = dict(difficulty_profile)\n"
                "        difficulty_profile['number_difficulty'] = 0.0\n"
                "    problem = PracticeOrchestrator.generate_problem(\n",
            )
        },
        command=["backend.app.practice_gen.validation.validate_matrix", "--node", "mat_g1_na_q1_7"],
        expected_check="§1A-reach valid samples approach the competency maximum",
        expect_output_contains=["value_reaches_max_max_sum", "Ceiling never approached"],
        baseline_must_not_contain=["value_reaches_max_max_sum"],
    ),
    Mutation(
        name="discrete_selection_not_reflected",
        asserts=["discrete_integrity"],
        description=(
            "Change the returned discrete profile after generation. The matrix must prove "
            "the requested option reached the item rather than merely accepting generation."
        ),
        # REPOINTED 2026-09-16, after this plant SURVIVED the full corpus. Diagnosed by
        # instrumenting the real path rather than by reading the validator (Mandate 2):
        # §1B pins `regrouping` on this node exactly as the plant assumed -- 10 calls at
        # `{'regrouping': 'none'}` were observed -- so the plant WAS reached. It simply
        # landed in a field the check does not read. `verify_discrete_dimension`
        # (validate_matrix.py:582) takes `given_values`, recomputes the real carries with
        # `count_addition_carries(a, b)`, and never consults `difficulty_profile`. So
        # rewriting the echoed profile changed nothing the verdict depended on. That is a
        # STRONGER check than comparing echoed metadata, so the check was right and the
        # mutation was testing the wrong surface.
        #
        # The plant now violates what the check actually asserts: the item is made to
        # carry while `regrouping: none` was the pinned request. 7 + 5 = 12 is exactly one
        # carry, so `carries == 0` fails. `correct_answer` is moved with it, so the item
        # stays arithmetically sound and this mutation proves §1B alone rather than also
        # tripping §1E's answer-key checks.
        #
        # The expected marker was also wrong and would never have matched: the validator
        # emits "does not reflect discrete option", not "not reflected".
        edits={
            "backend/app/practice_gen/pipeline.py": (
                "    result = problem.model_dump()\n"
                "    return result\n",
                "    result = problem.model_dump()\n"
                "    if node_id == 'mat_g1_na_q1_7' and difficulty_profile == {'regrouping': 'none'}:\n"
                "        result['given_values']['a'] = 7\n"
                "        result['given_values']['b'] = 5\n"
                "        result['correct_answer'] = 12\n"
                "    return result\n",
            )
        },
        command=["backend.app.practice_gen.validation.validate_matrix", "--node", "mat_g1_na_q1_7"],
        expected_check="§1B each pinned discrete option is reflected in the generated item",
        expect_output_contains=["discrete_integrity_regrouping_none", "does not reflect discrete option"],
        baseline_must_not_contain=["discrete_integrity_regrouping_none"],
    ),
    Mutation(
        name="discrete_selection_generation_crashes",
        asserts=["discrete_gen"],
        description=(
            "Crash one pinned discrete option. The matrix must name the option and seed "
            "rather than silently reduce discrete-domain coverage."
        ),
        # PLANT TYPE CHANGED 2026-09-16, after this SURVIVED the full corpus. It raised a
        # bare `RuntimeError`, and §1B answers RuntimeError with `except RuntimeError:
        # pass` -- a dispositioned limitation (validate_matrix.py ~1022): infeasibility is
        # inferred from the EXCEPTION TYPE, so a RuntimeError raised for any reason at all
        # reads as "legitimately infeasible" and the discrete value goes unchecked. The
        # plant was therefore indistinguishable from the thing the check deliberately
        # tolerates, and no change to the check could catch it without also failing every
        # genuinely infeasible combination.
        #
        # So the plant now raises a ValueError, which exercises the `except Exception`
        # branch that this assertion actually owns and which emits
        # `discrete_gen_<axis>_<value>` with the seed. What remains UNCOVERED, and is not
        # claimed by this mutation: a generation crash that surfaces as a RuntimeError is
        # still silently read as infeasible. Closing that needs a distinguishable
        # `Infeasible` exception from the generator, as the handler's own note says.
        edits={
            "backend/app/practice_gen/pipeline.py": (
                "    problem = PracticeOrchestrator.generate_problem(\n",
                "    if node_id == 'mat_g1_na_q1_7' and difficulty_profile == {'regrouping': 'none'}:\n"
                "        raise ValueError(f'planted discrete generation crash seed={seed}')\n"
                "    problem = PracticeOrchestrator.generate_problem(\n",
            )
        },
        command=["backend.app.practice_gen.validation.validate_matrix", "--node", "mat_g1_na_q1_7"],
        expected_check="§1B every pinned discrete option generates or fails by name",
        expect_output_contains=["discrete_gen_regrouping_none", "planted discrete generation crash", "seed="],
        baseline_must_not_contain=["discrete_gen_regrouping_none"],
    ),
    Mutation(
        name="answer_recomputation_input_missing",
        asserts=["answer_key_recomputation"],
        description=(
            "Remove an operand only from the serialized MCQ after its answer was built. "
            "Independent recomputation must fail by name instead of trusting the key."
        ),
        edits={
            "backend/app/practice_gen/pipeline.py": (
                "    result = problem.model_dump()\n"
                "    return result\n",
                "    result = problem.model_dump()\n"
                "    if node_id == 'mat_g1_na_q1_7' and formatter == 'mcq':\n"
                "        result['given_values'].pop('a', None)\n"
                "    return result\n",
            )
        },
        command=["backend.app.practice_gen.validation.validate_matrix", "--node", "mat_g1_na_q1_7"],
        expected_check="§1E answer keys are independently recomputable from served inputs",
        expect_output_contains=["answer_key_recomputation", "Could not recompute answer"],
        baseline_must_not_contain=["answer_key_recomputation"],
    ),
    Mutation(
        name="leaky_window",
        asserts=["window_containment"],
        description=(
            "Make the scalar->value map land ten ABOVE the maximum at t=1.0, so "
            "generation overshoots the competency ceiling. The mirror of "
            "boundary_off_by_one: that one proves §1A's 'must reach the maximum', this "
            "one proves §1B's 'must never exceed it'."
        ),
        # Previously this widened addition.py's sum filter (`a + b > max_result` ->
        # `+ 10`) and was a silent no-op: the generator is TARGET-driven, not
        # rejection-driven, so selection aims at the competency target and never picks
        # the extra pairs a wider filter admits. Widening `a_hi` as well changed nothing
        # for the same reason -- measured, 100 seeds, max sum stayed exactly 20 against a
        # ceiling of 20. A mutation that cannot breach cannot prove containment, and this
        # one scored SURVIVED for as long as it existed, reading as a broken §1A/§1B.
        # Corrupting the target is the only thing that actually overshoots: 36 breaches
        # in 60 seeds, sums to 30 against a ceiling of 20.
        edits={
            "backend/app/services/orchestrator.py": (
                '                    local_difficulty_profile[axis["name"]] = mapped_val\n',
                '                    if val >= 1.0 and isinstance(mapped_val, int):\n'
                '                        mapped_val = mapped_val + 10\n'
                '                    local_difficulty_profile[axis["name"]] = mapped_val\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_matrix", "--node", "mat_g1_na_q1_7"],
        expected_check="§1A/§1B (scalar boundary exactness / window containment)",
        expect_output_contains=["window_containment && exceeds ceiling"],
        baseline_must_not_contain=["exceeds ceiling"],
    ),
    Mutation(
        name="boundary_off_by_one",
        asserts=["scalar_exactness_1.0"],
        description="Make the scalar->value map land one below the maximum at t=1.0.",
        # Patch the orchestrator's scalar->value mapping, which is what actually
        # governs continuous axes on the serving path. dna/base.py's
        # interpolate()/log_interpolate() implement the same formula but are not
        # on this path, so mutating them changed nothing and the "mutation"
        # proved nothing about the harness. (That the formula exists in three
        # places at all is a doc_rem R2 violation, noted in IMPLEMENTATION_STATUS.)
        edits={
            "backend/app/services/orchestrator.py": (
                '                    local_difficulty_profile[axis["name"]] = mapped_val\n',
                '                    if val >= 1.0 and isinstance(mapped_val, int):\n'
                '                        mapped_val = mapped_val - 1\n'
                '                    local_difficulty_profile[axis["name"]] = mapped_val\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_matrix", "--node", "mat_g1_na_q1_7"],
        expected_check="§1A (maximum never reached at scalar 1.0)",
    ),
    Mutation(
        name="broken_formatter_combo",
        asserts=['pipeline_run'],
        description="Make the MCQ formatter raise for a variant value it claims to support.",
        edits={
            "backend/app/practice_gen/formatters/textual/fmt_mcq.py": (
                "    correct = ctx.correct_answer\n",
                "    correct = ctx.correct_answer\n"
                "    if (ctx.given_values or {}).get('operation') == 'add':\n"
                "        raise RuntimeError('planted mutation: mcq refuses addition')\n",
            )
        },
        command=["backend.app.practice_gen.validation.validate_matrix", "--node", "mat_g1_na_q1_7"],
        expected_check="§1C (variant x formatter execution matrix)",
    ),
    Mutation(
        name="answer_corruption",
        asserts=['answer_key_integrity'],
        description="Off-by-one the correct answer the MCQ formatter serves.",
        edits={
            "backend/app/practice_gen/formatters/textual/fmt_mcq.py": (
                # Anchored to line start. fmt_mcq gained a second FormattedProblem
                # return at a deeper indent, and a bare 8-space anchor is a substring
                # of the 12-space line, so the literal matched twice and _apply
                # aborted -- taking mutations 4..12 with it. The leading newline
                # tightens the anchor; it does not loosen the mutation.
                #
                # REPOINTED 2026-09-11: the served field became `correct_answer=correct`
                # when compare_pair's MCQ presentation started offering whole comparison
                # statements (`correct` is `ctx.correct_answer` on every other path). The
                # full table caught the stale anchor and REFUSED to run rather than
                # scoring a plant it never applied -- which is the whole reason a
                # `--only` run cannot stand in for the full one after content work.
                "\n        correct_answer=correct,\n",
                "\n        correct_answer=(correct + 1)\n"
                "        if isinstance(correct, int) and not isinstance(correct, bool)\n"
                "        else correct,\n",
            )
        },
        command=["backend.app.practice_gen.validation.validate_matrix", "--node", "mat_g1_na_q1_7"],
        expected_check="§1E (answer-key integrity)",
    ),
    Mutation(
        name="vocab_leak",
        asserts=['vocabulary_gating'],
        description=(
            "Append a NOT_YET_KNOWN term ('multiplication', forbidden on a G1 addition "
            "node) to the stem fmt_mcq actually emits. Content Rule 1 is the rule that "
            "stops a grade's items using a later grade's vocabulary, and §1D is the only "
            "machine check that enforces it."
        ),
        edits={},
        apply_fn=lambda: _plant_vocab_leak("multiplication"),
        command=["backend.app.practice_gen.validation.validate_matrix", "--node", "mat_g1_na_q1_7"],
        expected_check="§1D (vocabulary lint on formatted output)",
        # Exit code alone is not proof: name the term and the check together on one line.
        expect_output_contains=["NOT_YET_KNOWN && multiplication"],
        baseline_must_not_contain=["NOT_YET_KNOWN && multiplication"],
    ),
    Mutation(
        name="silent_substitution",
        asserts=['reverse_compatibility_check'],
        description=(
            "Disable both redundant gates so an unsupported variant/formatter pair is "
            "accepted silently instead of raising. A pipeline that substitutes rather "
            "than refuses will serve a later grade content its formatter cannot render."
        ),
        edits={},
        apply_fn=lambda: _plant_silent_substitution(),
        command=["backend.app.practice_gen.validation.validate_matrix", "--node", "mat_g1_na_q1_0"],
        expected_check="§1C-reverse (excluded combinations must raise)",
        expect_output_contains=["reverse_compatibility_check && did not raise an error"],
        baseline_must_not_contain=["did not raise an error"],
    ),
    Mutation(
        name="registry_drift",
        asserts=["compatibility_table"],
        description="Add a DNA concept to COMPATIBILITY with no module behind it.",
        edits={
            "backend/app/practice_gen/compatibility.py": (
                "COMPATIBILITY: Dict[str, List[str]] = {\n",
                "COMPATIBILITY: Dict[str, List[str]] = {\n"
                '    "planted_phantom_dna": ["mcq"],\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_compat", "--only", "table"],
        expected_check="_manifest.py import-time registry assertion",
        expect_output_contains=["planted_phantom_dna"],
    ),
    Mutation(
        name="orphan_node_mapping",
        asserts=["registry_coverage"],
        description=(
            "Add a NODE_TO_DNA mapping for a node the knowledge graph does not contain. "
            "Node-driven checks never visit an orphan, so registry coverage must compare "
            "the reverse direction explicitly."
        ),
        edits={
            "backend/app/practice_gen/registry.py": (
                "NODE_TO_DNA: Dict[str, List[str]] = {\n",
                "NODE_TO_DNA: Dict[str, List[str]] = {\n"
                '    "mat_g10_na_q1_999": ["addition"],  # planted orphan\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_compat", "--only", "coverage"],
        expected_check="§2 registry coverage (NODE_TO_DNA -> KG reverse direction)",
        expect_output_contains=[
            "NODE_TO_DNA node 'mat_g10_na_q1_999' is missing from the knowledge graph"
        ],
        baseline_must_not_contain=["mat_g10_na_q1_999"],
    ),
    Mutation(
        name="prerequisite_edge_loses_vocab",
        asserts=["kg_monotonicity"],
        description=(
            "Remove inherited vocabulary from the successor of a real "
            "prior_node_ids edge. This proves the validator follows declared graph "
            "edges rather than adjacency inferred from today's G1-3 node names."
        ),
        edits={},
        apply_fn=_plant_prerequisite_vocab_loss,
        command=["backend.app.practice_gen.validation.validate_compat", "--only", "monotonicity"],
        expected_check="§2 KG monotonicity on explicit prerequisite edges",
        expect_output_contains=["KG Monotonicity Error (edge"],
        baseline_must_not_contain=["KG Monotonicity Error (edge"],
    ),
    Mutation(
        name="dna_context_keeps_keyed_distractor",
        asserts=["dna_structure"],
        description=(
            "Append the keyed answer to the production QuestionContext distractors. "
            "The DNA gate must inspect produced contexts across mapped nodes and reject "
            "the invalid option with its node and deterministic seed."
        ),
        edits={
            "backend/app/practice_gen/generators/base_generator.py": (
                "    return ctx\n\n\n# ═══════════════════════════════════════════════",
                "    ctx.distractors.append(ctx.correct_answer)  # planted mutation\n"
                "    return ctx\n\n\n# ═══════════════════════════════════════════════",
            )
        },
        command=["backend.app.practice_gen.validation.validate_dna"],
        expected_check="§3 DNA structure on production contexts",
        expect_output_contains=["produced distractor equals correct answer"],
        baseline_must_not_contain=["produced distractor equals correct answer"],
    ),
    Mutation(
        name="dna_profile_becomes_unsatisfiable",
        asserts=["dna_difficulty_feasibility"],
        description=(
            "Collapse both Grade 1 addition operands to 1 so the declared regrouping "
            "profile has zero acceptance. The feasibility sweep must reach that grade "
            "and profile and fail by measured rate."
        ),
        edits={
            "backend/app/practice_gen/dna/na/addition.py": (
                '    "g1": {"a": (1, 50),  "b": (1, 50),  "max_result": 100},\n',
                '    "g1": {"a": (1, 1),   "b": (1, 1),   "max_result": 100},  # planted\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_dna"],
        expected_check="§3 DNA difficulty feasibility",
        expect_output_contains=["addition grade=1" , "acceptance rate 0.000 < MIN"],
        baseline_must_not_contain=["acceptance rate 0.000 < MIN"],
    ),
    Mutation(
        name="secondary_dna_vocab_leak",
        asserts=["vocab_audit_pass_rate"],
        description=(
            "Append a future term only when mat_g1_mg_q1_1 renders its secondary "
            "comparing_ordering DNA. The old concepts[0] audit never generated this "
            "mapping, so the leak was structurally invisible."
        ),
        edits={
            "backend/app/practice_gen/generators/base_generator.py": (
                "    # A caller-supplied interest is a learner-facing request, not analytics metadata.\n",
                "    if node_id == 'mat_g1_mg_q1_1' and dna.concept == 'comparing_ordering':\n"
                "        question_text += ' Use multiplication to check.'  # planted\n\n"
                "    # A caller-supplied interest is a learner-facing request, not analytics metadata.\n",
            )
        },
        command=["backend.app.practice_gen.validation.validate_vocab"],
        expected_check="vocabulary audit on every mapped DNA",
        expect_output_contains=[
            "DNA=comparing_ordering seed=0",
            "NOT_YET_KNOWN",
            "multiplication",
        ],
        baseline_must_not_contain=["DNA=comparing_ordering seed=0"],
    ),
    Mutation(
        name="secondary_dna_vocab_gate_leak",
        asserts=["static_vocab_gated_lint"],
        description=(
            "Put a future term in a VocabGated fallback owned by a secondary DNA. "
            "The static lint must audit every node mapping, not concepts[0] only."
        ),
        edits={
            "backend/app/practice_gen/dna/na/comparing_ordering.py": (
                'VOCAB_GT    = VocabGated(requires_vocab="greater than", preferred="greater than", fallback="bigger than")\n',
                'VOCAB_GT    = VocabGated(requires_vocab="greater than", preferred="greater than", fallback="multiplication")  # planted\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_vocab"],
        expected_check="static VocabGated lint on secondary DNA mappings",
        expect_output_contains=[
            "static_vocab_gated_lint",
            "DNA 'comparing_ordering'",
            "multiplication",
        ],
        baseline_must_not_contain=["DNA 'comparing_ordering' instance"],
    ),
    Mutation(
        name="interest_theme_changes_final_answer",
        asserts=["interest_invariance"],
        description=(
            "Corrupt the final mathematical answer only for one supported interest on "
            "one real node/DNA. This reaches the student-path formatter and proves the "
            "all-node/all-theme invariance gate is not a metadata-only check. "
            "MOVED 2026-10-02 from mat_g1_na_q1_7 to mat_g1_na_q2_4: ruling 15 composed "
            "q1_7's text formatters away, and the visual formatters it now serves at all "
            "five interest seeds recompute the answer from the operands, never reading "
            "ctx.correct_answer -- so the plant stopped reaching the served item and the "
            "mutation SURVIVED with the check intact (Mandate 2, cause 2). Simulated "
            "in-process on every non-composed addition node first: q2_4 surfaces it in "
            "28 comparisons, and it names no medium, so composition cannot reach it."
        ),
        edits={
            "backend/app/practice_gen/generators/base_generator.py": (
                "    ctx = QuestionContext(\n"
                "        values=values,\n",
                "    if (node_id == 'mat_g1_na_q2_4' and dna.concept == 'addition'\n"
                "            and interest_theme == 'bible'):\n"
                "        correct_answer += 1  # planted mutation\n"
                "    ctx = QuestionContext(\n"
                "        values=values,\n",
            )
        },
        command=["backend.app.practice_gen.validation.validate_interest"],
        expected_check="final student-path interest invariance",
        expect_output_contains=[
            "mat_g1_na_q2_4/addition",
            "correct_answer differs across themes",
        ],
        baseline_must_not_contain=["correct_answer differs across themes"],
    ),
    Mutation(
        name="interest_theme_dropped_after_formatting",
        asserts=["interest_theme_visibility"],
        description=(
            "Discard the fallback theme cue after a formatter rebuilds the question. "
            "The metadata and answer remain correct, so only the learner-visible "
            "delivery assertion can distinguish this from a successfully themed item."
        ),
        edits={
            "backend/app/services/orchestrator.py": (
                '                problem.question_text = f"{ctx.interest_cue} {problem.question_text}"\n',
                "                problem.question_text = problem.question_text  # planted: theme disappears\n",
            )
        },
        command=["backend.app.practice_gen.validation.validate_interest"],
        expected_check="final student-path learner-visible interest delivery",
        expect_output_contains=[
            "FAIL interest_theme_visibility",
            "no declared theme value reached",
            "seed=731",
        ],
        baseline_must_not_contain=["FAIL interest_theme_visibility"],
    ),
    Mutation(
        name="lab_route_drops_interest",
        asserts=["lab_portal_equivalence"],
        description=(
            "Drop the requested interest only in the Lab v2 generation seam. The "
            "pipeline remains healthy and the portal still serves the themed problem; "
            "only an executed field-for-field route comparison catches the preview drift."
        ),
        edits={
            "backend/app/routes/matatag_router.py": (
                "        student_interest=interest_theme,\n",
                "        student_interest=None,  # planted Lab/portal drift\n",
            )
        },
        command=["backend.app.practice_gen.validation.validate_compat", "--only", "equivalence"],
        expected_check="behavioral Lab v2/student-portal equivalence",
        expect_output_contains=[
            "FAIL lab_portal_equivalence",
            "Lab/portal mismatch",
            "differing fields",
            "seed=",
        ],
        baseline_must_not_contain=["Lab/portal mismatch"],
    ),
    # ------------------------------------------------------------------------
    # §5 and §6 — the two stages that have actually been defeated.
    #
    # The seven mutations above cover the machine stages (§1A-§1F, §2, §3), none
    # of which has ever been faked. §5 was defeated twice by fabricated reviews
    # and §6 once by a provider table where a generic formatter satisfied every
    # clause, and the harness planted nothing for either. A green mutation run
    # said the boundary/formatter/vocab checks work; it said nothing about the
    # checks that had failed three times between them.
    # ------------------------------------------------------------------------
    Mutation(
        name="wildcard_provider",
        asserts=['capability_generic_formatter_6D'],
        description=(
            "Replace a capability's real, discriminating provider with the generic "
            "textual formatter family -- the exact shape that neutralised §6C in "
            "August 2026, when 474 of 485 entries listed mcq/cloze/true_false/"
            "error_detect and every clause was satisfied by text."
        ),
        edits={},
        apply_fn=lambda: _plant_wildcard_provider("count_forward_from_a_given_number"),
        # SCOPED to the Phase 1 band 2026-09-16. Unscoped, this command also runs the
        # Phase 2 attestation half, whose 218 genuine findings made the baseline exit 1 --
        # so the proof was rejected for a red baseline (Mandate 5) and the assertion read
        # as having no mutation at all. §6D is a Phase 1 check, `--phase 1` exits 0 on the
        # current tree, and the plant still reaches the code §6D executes.
        # Scoped since 2026-10-17 (owner ruling 53): the five standing Phase 1 content
        # findings no longer sit under a floor, so this CONTENT proof runs on the lc the
        # plant reaches, whose baseline is clean (Mandate 5).
        command=["backend.app.practice_gen.validation.validate_capability", "--phase", "1", "--node-ids", "mat_g1_na_q1_0"],
        expected_check="§6D (a generic textual formatter is not a provider)",
        # Must name the capability AND cite §6D: exiting non-zero is not proof
        # while the honest §6D queue is open.
        expect_output_contains=["count_forward_from_a_given_number && §6D"],
        baseline_must_not_contain=["count_forward_from_a_given_number && §6D"],
    ),
    Mutation(
        name="contradicted_attestation",
        # RE-ANCHORED 2026-10-09 (H2, owner ruling 27). From 2026-09-16 to H2 this ran the
        # unscoped module, whose baseline was red on the CONTRADICTED queue, so it was
        # INVALID by construction. It now runs the Phase 2 half scoped to the ONE lc the
        # plant lands on, `mat_g3_mg_q1_5` (the only lc that requires
        # draw_line_relationships; 0 Phase 2 findings, measured that day), through
        # `validate_capability_attestation(node_ids)` -- the same function run_all calls
        # unscoped. Content debt on other lcs can no longer redden its baseline; debt ON
        # this lc would, and the fix then is to move the plant to a clean lc, never to
        # loosen the marker. Scope limit: see `validate_capability._scoped_records`.
        asserts=['capability_contradicted_6F'],
        description=(
            "Re-register a capability a blind Attester already ruled NOT_PROVIDED -- the "
            "regression §6F exists to stop. Until 2026-08-20 an Attester verdict took "
            "effect only if the Fixer chose to act on it, which is the same "
            "author-verifying-itself structure the role was created to break."
        ),
        edits={},
        apply_fn=lambda: _plant_contradicted_entry("draw_line_relationships"),
        command=["backend.app.practice_gen.validation.validate_capability",
                 "--phase", "2", "--node-ids", "mat_g3_mg_q1_5"],
        expected_check="§6F (blind Attester verdict contradicted by the table)",
        expect_output_contains=["CONTRADICTED && draw_line_relationships"],
        baseline_must_not_contain=["CONTRADICTED && draw_line_relationships"],
    ),
    Mutation(
        name="orphan_provider",
        asserts=['capability_orphan_provider_6A'],
        description=(
            "Register a capability no node requires. Every §6 check is driven by a "
            "node's `requires`, so nothing read such an entry at all -- it was never "
            "attested, never contradicted and never provision-checked, while standing "
            "ready to pre-approve the first future node whose competency extracts that "
            "id, with no Attester having seen a rendered sample of it."
        ),
        edits={},
        apply_fn=lambda: _plant_orphan_provider(),
        # Scoped since 2026-10-17 (owner ruling 53): the five standing Phase 1 content
        # findings no longer sit under a floor, so this CONTENT proof runs on the lc the
        # plant reaches, whose baseline is clean (Mandate 5).
        command=["backend.app.practice_gen.validation.validate_capability", "--phase", "1", "--node-ids", "mat_g1_na_q1_0"],
        expected_check="§6A (a provider entry no requirement reaches)",
        expect_output_contains=[f"{_ORPHAN_PROVIDER} && but no node's `requires` names it"],
        baseline_must_not_contain=[f"{_ORPHAN_PROVIDER} && but no node's `requires` names it"],
    ),
    Mutation(
        name="stale_attestation",
        asserts=['capability_stale_attestation_6F'],
        description=(
            "Drift the content an Attester judged, leaving the verdict on file. Without a "
            "freshness pass the contract has a permanent hole: attest everything once, "
            "then change generators freely, and run_all keeps exiting 0 on evidence about "
            "content that no longer exists."
        ),
        # MIGRATED 2026-09-12 off the live corpus. This plant used to edit a real
        # agent-authored review file, which bound its proof to bytes Phase 1 may not
        # read and the fingerprint does not cover, and made it unprovable on a fresh
        # clone. It now plants into an isolated corpus built from live renders; the
        # driver runs a CLEAN build first, so every run carries its own positive
        # control. See tests/isolated_corpus.py.
        edits={
            "tests/isolated_corpus.py": (
                'PLANT: Optional[str] = None\n',
                "PLANT: Optional[str] = 'attestation_stale'\n",
            )
        },
        command=["tests.isolated_corpus", "--gate", "attestation"],
        expected_check="§6F freshness (attestation is about content that still exists)",
        expect_output_contains=["isolated_plant_attestation", 'is STALE (§6F) at seed'],
        baseline_must_not_contain=["isolated_plant_attestation", "FAIL isolated_control_attestation"],
    ),
    Mutation(
        name="attestation_answer_drift",
        asserts=['capability_stale_attestation_6F'],
        description=(
            "Move the answer an attestation was filed against while its stem stays "
            "byte-identical. Until 2026-09-10 §6F compared the stem and nothing else, so "
            "a capability verdict outlived the answer changing under it -- the drift "
            "shape §5 has expired reviews for since `stale_answer_same_key`."
        ),
        # MIGRATED 2026-09-12 off the live corpus. This plant used to edit a real
        # agent-authored review file, which bound its proof to bytes Phase 1 may not
        # read and the fingerprint does not cover, and made it unprovable on a fresh
        # clone. It now plants into an isolated corpus built from live renders; the
        # driver runs a CLEAN build first, so every run carries its own positive
        # control. See tests/isolated_corpus.py.
        edits={
            "tests/isolated_corpus.py": (
                'PLANT: Optional[str] = None\n',
                "PLANT: Optional[str] = 'attestation_answer_drift'\n",
            )
        },
        command=["tests.isolated_corpus", "--gate", "attestation"],
        expected_check="§6F freshness (the keyed value, not just the stem)",
        expect_output_contains=["isolated_plant_attestation", 'no longer keys the same answer'],
        baseline_must_not_contain=["isolated_plant_attestation", "FAIL isolated_control_attestation"],
    ),
    Mutation(
        name="attestation_option_drift",
        asserts=['capability_stale_attestation_6F'],
        description=(
            "Move one offered distractor under an unchanged stem and key, and separately "
            "turn a non-choice item into a choice item -- the two branches of §6F's "
            "option comparison, planted together so one run says whether both fire. The "
            "Attester is shown the option list under every sample, so its verdict rests "
            "on options §6F did not compare at all before 2026-09-10."
        ),
        # MIGRATED 2026-09-12 off the live corpus. This plant used to edit a real
        # agent-authored review file, which bound its proof to bytes Phase 1 may not
        # read and the fingerprint does not cover, and made it unprovable on a fresh
        # clone. It now plants into an isolated corpus built from live renders; the
        # driver runs a CLEAN build first, so every run carries its own positive
        # control. See tests/isolated_corpus.py.
        edits={
            "tests/isolated_corpus.py": (
                'PLANT: Optional[str] = None\n',
                "PLANT: Optional[str] = 'attestation_option_drift'\n",
            )
        },
        command=["tests.isolated_corpus", "--gate", "attestation"],
        expected_check="§6F freshness (the offered options, as §5 compares them)",
        expect_output_contains=["isolated_plant_attestation", 'no longer offered the same options'],
        baseline_must_not_contain=["isolated_plant_attestation", "FAIL isolated_control_attestation"],
    ),
    Mutation(
        name="attestation_drops_options",
        # RE-ANCHORED 2026-10-09 (H2, owner ruling 27): scoped to the lc the marker names,
        # `_ATTEST_UNADJUDICABLE_NODE` (0 Phase 2 findings, measured that day), for the
        # reason written on `contradicted_attestation`. The plant changes fmt_true_false
        # for every lc; the scope only decides which lc's findings the proof reads.
        asserts=['capability_attestation_options_recorded_6F'],
        description=(
            "Make a formatter start emitting an option table on a node whose filed "
            "attestation carries none -- the exact state 137 of 151 live records were "
            "found in, because the record skeleton in tests/attester_packets.py copied "
            "four fields and dropped the `options` the Attester was actually shown. "
            "Planted in the GENERATOR rather than the record because that is how the "
            "state arises: a record cannot be repaired into carrying options it never "
            "recorded, so the only honest signal is the live render growing them."
        ),
        edits={
            "backend/app/practice_gen/formatters/textual/fmt_true_false.py": (
                '    format_data = {\n'
                '        "statement": statement,\n'
                '        "is_true": is_true,\n'
                '        "correct_answer": is_true,\n'
                '    }\n',
                '    format_data = {\n'
                '        "statement": statement,\n'
                '        "is_true": is_true,\n'
                '        "correct_answer": is_true,\n'
                '        "options": [\n'
                '            {"key": "A", "value": True, "is_correct": is_true},\n'
                '            {"key": "B", "value": False, "is_correct": not is_true},\n'
                '        ],\n'
                '    }\n',
            ),
        },
        command=["backend.app.practice_gen.validation.validate_capability",
                 "--phase", "2", "--node-ids", _ATTEST_UNADJUDICABLE_NODE],
        expected_check="§6F adjudicability (an attestation must carry the choices it was shown)",
        expect_output_contains=[
            f"{_ATTEST_UNADJUDICABLE_NODE} && records no 'options' at seed"],
        baseline_must_not_contain=[
            f"{_ATTEST_UNADJUDICABLE_NODE} && records no 'options' at seed"],
    ),
    Mutation(
        name="template_review",
        asserts=['judgment_rationale_skeleton_5'],
        description=(
            "Staple one fill-in-the-blank rationale, with the node ID substituted "
            "in, onto four separate reviews -- the fabrication that passed every "
            "check this repo had, twice, because verbatim-reuse detection compares "
            "byte equality and a substituted node ID is not byte-identical."
        ),
        # MIGRATED 2026-09-12 off the live corpus. This plant used to edit a real
        # agent-authored review file, which bound its proof to bytes Phase 1 may not
        # read and the fingerprint does not cover, and made it unprovable on a fresh
        # clone. It now plants into an isolated corpus built from live renders; the
        # driver runs a CLEAN build first, so every run carries its own positive
        # control. See tests/isolated_corpus.py.
        edits={
            "tests/isolated_corpus.py": (
                'PLANT: Optional[str] = None\n',
                "PLANT: Optional[str] = 'template_skeleton'\n",
            )
        },
        command=["tests.isolated_corpus", "--gate", "judgment"],
        expected_check="§5 (rationale-skeleton clustering)",
        expect_output_contains=["isolated_plant_judgment", 'template rationale:'],
        baseline_must_not_contain=["isolated_plant_judgment", "FAIL isolated_control_judgment"],
    ),
    # ------------------------------------------------------------------------
    # §5's other five assertions (2026-09-10), plus the sixth added with them.
    #
    # Every §5 command below runs with `--all`. §5's CLI prints the first 40 findings by
    # default, and while the re-review queue is open it reports hundreds -- a planted
    # violation that lands past the cut is scored SURVIVED, which reports a hole in the
    # harness where the hole is really in the test (Scaling Mandate 2). `--all` is display
    # only; the error set, the count and the exit code are identical either way, and the
    # `baseline_must_not_contain` probe then runs against the WHOLE corpus rather than
    # its first 40 lines.
    # ------------------------------------------------------------------------
    Mutation(
        name="stale_review_undetected",
        asserts=['judgment_review_freshness_5'],
        description=(
            "Rewrite a CURRENTLY-FRESH sample's recorded stem so it no longer matches "
            "what the pipeline renders. Freshness is what makes a review expire rather "
            "than become a checkbox, it produces 512 of §5's findings on this tree, and "
            "until now nothing had shown it firing."
        ),
        # MIGRATED 2026-09-12 off the live corpus. This plant used to edit a real
        # agent-authored review file, which bound its proof to bytes Phase 1 may not
        # read and the fingerprint does not cover, and made it unprovable on a fresh
        # clone. It now plants into an isolated corpus built from live renders; the
        # driver runs a CLEAN build first, so every run carries its own positive
        # control. See tests/isolated_corpus.py.
        edits={
            "tests/isolated_corpus.py": (
                'PLANT: Optional[str] = None\n',
                "PLANT: Optional[str] = 'stale_stem'\n",
            )
        },
        command=["tests.isolated_corpus", "--gate", "judgment"],
        expected_check="§5 freshness (a review may not outlive the content it judged)",
        expect_output_contains=["isolated_plant_judgment", 'no longer renders the content that was judged'],
        baseline_must_not_contain=["isolated_plant_judgment", "FAIL isolated_control_judgment"],
    ),
    Mutation(
        name="stale_answer_same_key",
        asserts=['judgment_review_freshness_5'],
        description=(
            "Move the correct value onto a distractor that was ALREADY offered, keeping "
            "the stem, the option multiset and the A-D key byte-identical. Until "
            "2026-09-10 the answer comparison read the raw `correct_answer` field, which "
            "is a KEY on the 59 read_mcq nodes, so this drift passed every §5 gate."
        ),
        # MIGRATED 2026-09-12 off the live corpus. This plant used to edit a real
        # agent-authored review file, which bound its proof to bytes Phase 1 may not
        # read and the fingerprint does not cover, and made it unprovable on a fresh
        # clone. It now plants into an isolated corpus built from live renders; the
        # driver runs a CLEAN build first, so every run carries its own positive
        # control. See tests/isolated_corpus.py.
        edits={
            "tests/isolated_corpus.py": (
                'PLANT: Optional[str] = None\n',
                "PLANT: Optional[str] = 'stale_answer_same_key'\n",
            )
        },
        command=["tests.isolated_corpus", "--gate", "judgment"],
        expected_check="§5 freshness (the keyed VALUE, not the slot it landed in)",
        expect_output_contains=["isolated_plant_judgment", 'no longer keys the same answer'],
        baseline_must_not_contain=["isolated_plant_judgment", "FAIL isolated_control_judgment"],
    ),
    Mutation(
        name="review_schema_incomplete",
        asserts=['judgment_review_schema_5'],
        description=(
            "Delete a required finding from a review and cut its seed list below the "
            "distinct-seed quorum -- two independent branches of the schema gate, so one "
            "run says whether both still fire."
        ),
        # MIGRATED 2026-09-12 off the live corpus. This plant used to edit a real
        # agent-authored review file, which bound its proof to bytes Phase 1 may not
        # read and the fingerprint does not cover, and made it unprovable on a fresh
        # clone. It now plants into an isolated corpus built from live renders; the
        # driver runs a CLEAN build first, so every run carries its own positive
        # control. See tests/isolated_corpus.py.
        edits={
            "tests/isolated_corpus.py": (
                'PLANT: Optional[str] = None\n',
                "PLANT: Optional[str] = 'schema_incomplete'\n",
            )
        },
        command=["tests.isolated_corpus", "--gate", "judgment"],
        expected_check="§5 schema (seeds, samples, six findings, verdicts)",
        expect_output_contains=["isolated_plant_judgment", 'findings missing required items'],
        baseline_must_not_contain=["isolated_plant_judgment", "FAIL isolated_control_judgment"],
    ),
    Mutation(
        name="fabricated_quote",
        asserts=['judgment_quote_provenance_5'],
        description=(
            "Quote, in a rationale, a span that appears nowhere in that review's own "
            "packet or competency text -- the mechanism by which 115 of 151 fabricated "
            "reviews cited stems they were never shown. "
            "CORRECTED 2026-09-24: that 115 was counted with a provenance corpus "
            "that omitted hints, cloze text, visual payload/render and requirement "
            "clauses -- all of which the blind packet prints -- so it is an UPPER "
            "BOUND on fabrication, not a verified count. The same narrow corpus "
            "produced 4 false findings against a genuine review on mat_g3_na_q4_7. "
            "The fabrication conclusion stands on the reviews being template "
            "all-PASS stubs, which is separately evidenced; only the count is "
            "unreliable. See _provenance_corpus."
        ),
        # MIGRATED 2026-09-12 off the live corpus. This plant used to edit a real
        # agent-authored review file, which bound its proof to bytes Phase 1 may not
        # read and the fingerprint does not cover, and made it unprovable on a fresh
        # clone. It now plants into an isolated corpus built from live renders; the
        # driver runs a CLEAN build first, so every run carries its own positive
        # control. See tests/isolated_corpus.py.
        edits={
            "tests/isolated_corpus.py": (
                'PLANT: Optional[str] = None\n',
                "PLANT: Optional[str] = 'fabricated_quote'\n",
            )
        },
        command=["tests.isolated_corpus", "--gate", "judgment"],
        expected_check="§5 quote provenance (a rationale may only cite what it was shown)",
        expect_output_contains=["isolated_plant_judgment", "appears nowhere in this review's own samples_reviewed"],
        baseline_must_not_contain=["isolated_plant_judgment", "FAIL isolated_control_judgment"],
    ),
    Mutation(
        name="verbatim_rationale_reuse",
        asserts=['judgment_rationale_verbatim_5'],
        description=(
            "Copy one node's rationale byte-for-byte onto another node's same finding. "
            "The donor is chosen quote-free so the copy trips verbatim reuse ALONE -- a "
            "mutation that fires two gates cannot say which one it proved."
        ),
        # MIGRATED 2026-09-12 off the live corpus. This plant used to edit a real
        # agent-authored review file, which bound its proof to bytes Phase 1 may not
        # read and the fingerprint does not cover, and made it unprovable on a fresh
        # clone. It now plants into an isolated corpus built from live renders; the
        # driver runs a CLEAN build first, so every run carries its own positive
        # control. See tests/isolated_corpus.py.
        edits={
            "tests/isolated_corpus.py": (
                'PLANT: Optional[str] = None\n',
                "PLANT: Optional[str] = 'verbatim_rationale'\n",
            )
        },
        command=["tests.isolated_corpus", "--gate", "judgment"],
        expected_check="§5 verbatim rationale reuse across nodes",
        expect_output_contains=["isolated_plant_judgment", 'is copied verbatim from'],
        baseline_must_not_contain=["isolated_plant_judgment", "FAIL isolated_control_judgment"],
    ),
    Mutation(
        name="single_reviewer_identity",
        asserts=['judgment_reviewer_plurality_5'],
        description=(
            "Stamp one `reviewed_by` identity across more nodes than a blind batch may "
            "hold. §6H's twin has been proven since 2026-08-28; §5's original was not, "
            "so the older of the two plurality gates was the unproven one."
        ),
        # MIGRATED 2026-09-12 off the live corpus. This plant used to edit a real
        # agent-authored review file, which bound its proof to bytes Phase 1 may not
        # read and the fingerprint does not cover, and made it unprovable on a fresh
        # clone. It now plants into an isolated corpus built from live renders; the
        # driver runs a CLEAN build first, so every run carries its own positive
        # control. See tests/isolated_corpus.py.
        edits={
            "tests/isolated_corpus.py": (
                'PLANT: Optional[str] = None\n',
                "PLANT: Optional[str] = 'single_reviewer'\n",
            )
        },
        command=["tests.isolated_corpus", "--gate", "judgment"],
        expected_check="§5 reviewer plurality (one identity may not span the tree)",
        expect_output_contains=["isolated_plant_judgment", 'reviewer plurality:'],
        baseline_must_not_contain=["isolated_plant_judgment", "FAIL isolated_control_judgment"],
    ),
    Mutation(
        name="mcq_reviewed_without_options",
        asserts=['judgment_options_recorded_5'],
        description=(
            "Delete the recorded options from a sample whose live render still offers "
            "some. Until 2026-09-10 that was a silent skip -- 505 of 2026 recorded "
            "samples were in that state, with the option comparison switched off and, on "
            "read_mcq, the answer unresolvable, and nothing said so."
        ),
        # MIGRATED 2026-09-12 off the live corpus. This plant used to edit a real
        # agent-authored review file, which bound its proof to bytes Phase 1 may not
        # read and the fingerprint does not cover, and made it unprovable on a fresh
        # clone. It now plants into an isolated corpus built from live renders; the
        # driver runs a CLEAN build first, so every run carries its own positive
        # control. See tests/isolated_corpus.py.
        edits={
            "tests/isolated_corpus.py": (
                'PLANT: Optional[str] = None\n',
                "PLANT: Optional[str] = 'options_dropped'\n",
            )
        },
        command=["tests.isolated_corpus", "--gate", "judgment"],
        expected_check="§5 option adjudicability (a choice item must carry its choices)",
        expect_output_contains=["isolated_plant_judgment", "records no 'options'"],
        baseline_must_not_contain=["isolated_plant_judgment", "FAIL isolated_control_judgment"],
    ),
    # ------------------------------------------------------------------------
    # The §6 phase seam (2026-09-08). §6A-§6E need no agent-authored artifact and
    # run in Phase 1; §6F-§6H read validation_reports/attestation/ and run in
    # Phase 2. Both halves lived in one function until this split, so 75 findings
    # that compute in 0.1s sat in a backlog that costs 9.9s to recompute. A seam
    # held only by a docstring is a convention; these two mutations are what make
    # it a contract.
    # ------------------------------------------------------------------------
    Mutation(
        name="attestation_leaks_into_phase1",
        # RE-ANCHORED 2026-10-09 (H2, owner ruling 27). It carried the "cannot be scoped
        # to --phase 1" comment its two siblings above carry, which was never true of THIS
        # plant: it lands in the Phase 1 half, and `capability_phase_boundary_6` is a
        # Phase 1 check. It ran unscoped, so the red Phase 2 queue made it INVALID. It now
        # runs `--phase 1` on `mat_g1_na_q1_0` (0 Phase 1 findings, 8 attestation records:
        # with the corpus absent its leaked read reports every capability UNATTESTED, so
        # the boundary probe sees the two runs differ). The anchor moved with H2's tagging
        # of Phase 1 findings by emitting function.
        asserts=['capability_phase_boundary_6'],
        description=(
            "Read the attestation corpus from the Phase 1 (artifact-free) half -- the "
            "one-line convenience that would silently make the fast band unrunnable "
            "without an agent-authored artifact on disk, while still exiting 0."
        ),
        edits={
            "backend/app/practice_gen/validation/validate_capability.py": (
                "    rows, guard = _declared_nodes(node_ids)\n"
                "    tagged = _tag(\"capability_provenance_6A\", guard)\n"
                "    for node_id, competency, requires, ignore in rows:\n",
                "    rows, guard = _declared_nodes(node_ids)\n"
                "    tagged = _tag(\"capability_provenance_6A\", guard)\n"
                "    _leaked = _load_attestations()  # planted mutation: Phase 1 reads the corpus\n"
                "    for node_id, competency, requires, ignore in rows:\n"
                "        tagged += _tag(CONTENT_ROLLUP, _validate_attestation(node_id, requires, _leaked))\n",
            )
        },
        command=["backend.app.practice_gen.validation.validate_capability",
                 "--phase", "1", "--node-ids", "mat_g1_na_q1_0"],
        expected_check="§6 phase boundary (Phase 1 must run with the attestation corpus absent)",
        expect_output_contains=["capability_phase_boundary_6 && is not"],
        baseline_must_not_contain=["capability_phase_boundary_6"],
    ),
    Mutation(
        name="phase_ref_misassigned",
        asserts=['capability_phase_partition_6'],
        description=(
            "Relabel §6D as Phase 2 while `_validate_provision` keeps reporting it from "
            "the Phase 1 half. Registry and execution disagreeing is how a check's cost "
            "moves between bands without anyone deciding to move it -- the state §6 was "
            "already in, with six refs added on one boolean."
        ),
        edits={
            # Repointed 2026-09-09: CHECK_PHASE moved to _manifest when the seam was
            # applied harness-wide (§5 is Phase 2 for the same reason §6F is), and
            # validate_capability now derives its §6 slice from there.
            "backend/app/practice_gen/validation/_manifest.py": (
                '"§6C": 1, "§6D": 1, "§6E": 1,',
                '"§6C": 1, "§6D": 2, "§6E": 1,',
            )
        },
        # SCOPED to the Phase 1 band 2026-09-16, for the same reason as
        # `wildcard_provider`: the unscoped command's baseline is red from the Phase 2
        # attestation queue. The partition check reports from the Phase 1 half, which is
        # where this plant lands.
        # --integrity-only since 2026-10-17 (owner ruling 53): the five standing Phase 1
        # content findings no longer sit under a floor, so this INTEGRITY proof reports
        # integrity labels only (Mandate 5).
        command=["backend.app.practice_gen.validation.validate_capability", "--phase", "1", "--integrity-only"],
        expected_check="§6 per-phase reconciliation (a finding may only cite refs of its own phase)",
        expect_output_contains=["capability_phase_partition_6 && §6D"],
        baseline_must_not_contain=["capability_phase_partition_6"],
    ),
    Mutation(
        name="template_attestation",
        asserts=['attester_reasoning_skeleton_6G'],
        description=(
            "Staple one fill-in-the-blank reasoning, with the clause substituted in, "
            "onto four live Attester verdicts. §6F passes it untouched -- the packet is "
            "unchanged so freshness holds, the verdicts exist, nothing contradicts them. "
            "This is the §5 fabrication aimed at a surface four times larger (787 "
            "verdicts against 151 reviews), dispatched in unattended batches nobody reads."
        ),
        # MIGRATED 2026-09-12 off the live corpus. This plant used to edit a real
        # agent-authored review file, which bound its proof to bytes Phase 1 may not
        # read and the fingerprint does not cover, and made it unprovable on a fresh
        # clone. It now plants into an isolated corpus built from live renders; the
        # driver runs a CLEAN build first, so every run carries its own positive
        # control. See tests/isolated_corpus.py.
        edits={
            "tests/isolated_corpus.py": (
                'PLANT: Optional[str] = None\n',
                "PLANT: Optional[str] = 'attester_template'\n",
            )
        },
        command=["tests.isolated_corpus", "--gate", "attestation"],
        expected_check="§6G (attester reasoning-skeleton clustering)",
        expect_output_contains=["isolated_plant_attestation", 'attester boilerplate (§6G)'],
        baseline_must_not_contain=["isolated_plant_attestation", "FAIL isolated_control_attestation"],
    ),
    # ---------------------------------------------------------------------------
    # 2026-08-26: the four checks below were registered and binding but had no
    # mutation, so nothing had ever shown them failing. §1C-coverage in particular
    # is the check that caught mat_g3_na_q3_1 -- a node whose execution matrix is
    # empty, which renders no problems at all and would otherwise report PASS. The
    # harness's single most valuable catch was made by an unproven check.
    # ---------------------------------------------------------------------------
    Mutation(
        name="empty_execution_matrix",
        asserts=['empty_execution_matrix'],
        description=(
            "Rename the two task_type values mat_g1_na_q1_9's competency binds, so no "
            "variant combination survives filtering. This is the live shape of "
            "mat_g3_na_q3_1: a competency naming task_types the DNA does not support, "
            "leaving a node that generates nothing while every per-problem check "
            "vacuously passes -- there are no problems to fail on."
        ),
        edits={
            "backend/app/practice_gen/compatibility.py": (
                '            "expanded_form", "counting_up", "putting_together",\n',
                '            "expanded_form", "counting_up_PLANTED", "putting_together_PLANTED",\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_matrix", "--node", "mat_g1_na_q1_9"],
        expected_check="§1C-coverage (every node/DNA/formatter has a non-empty execution matrix)",
        expect_output_contains=["empty_execution_matrix"],
        baseline_must_not_contain=["empty_execution_matrix"],
    ),
    Mutation(
        name="answer_leak_in_stem",
        asserts=['answer_leak_in_stem'],
        description=(
            "Reduce the stem to the answer itself, so the student need only copy it -- "
            "'Jose has lunch at 1:30. What time is that?'. "
            "SCOPE, verified by instrumenting the rendered path rather than reading the "
            "validator: §1F fires ONLY when the answer is the stem's sole numeric datum. "
            "An earlier version of this mutation appended 'It is 70.' to a counting stem "
            "('66, 67, 68, 69, ___? It is 70.') and SURVIVED -- the stem carried five "
            "numbers, so the check declined it by design. That narrowing is deliberate "
            "(conflating it with degenerate-operand items fired on 3,702 well-formed "
            "identity facts), but it means §1F does NOT catch a leak in a stem that "
            "carries any other number. That blind spot was real; it is CLOSED as of "
            "2026-08-28 by a second, independent path (see stem_declares_the_answer) "
            "that asks whether the stem DECLARES the answer rather than merely "
            "contains it. This mutation still pins the narrow form, which must keep "
            "working on its own."
        ),
        # Planted in `mcq`, not `numeric_input`: the first attempt targeted
        # fmt_numeric_input and SURVIVED, because no node under test advertises that
        # formatter -- the mutation never reached the code §1F executes. That is the
        # second cause of a surviving mutation (a moved/unreachable anchor), not a
        # broken check, and the fix is to land it on the executed path.
        edits={
            "backend/app/practice_gen/formatters/textual/fmt_mcq.py": (
                "        question_text = _build_pure_question(ctx)\n",
                "        question_text = f\"The answer is {ctx.correct_answer}. What is it?\"\n",
            )
        },
        command=["backend.app.practice_gen.validation.validate_matrix", "--node", "mat_g1_na_q1_0"],
        expected_check="§1F (question stem does not leak its own answer)",
        expect_output_contains=["answer_leak_in_stem"],
        baseline_must_not_contain=["answer_leak_in_stem"],
    ),
    Mutation(
        name="inverted_number_line",
        asserts=['visual_payload'],
        description=(
            "Swap a number line's start and end so the axis runs backwards. Every other "
            "stage reads TEXT: the stem still says 'what number is marked?' and reads "
            "perfectly, while the picture the student is shown is incoherent. §1G is the "
            "only check that looks at visual_params at all, across the 71 of 151 nodes "
            "that render one."
        ),
        edits={},
        apply_fn=lambda: _invert_number_line_axis(),
        command=["backend.app.practice_gen.validation.validate_matrix", "--node", "mat_g1_na_q1_0"],
        expected_check="§1G (rendered visual payload is real and self-consistent)",
        expect_output_contains=["visual_payload", "is not below end"],
        baseline_must_not_contain=["is not below end"],
    ),
    Mutation(
        name="unservable_advertised_formatter",
        asserts=['advertised_formatters_are_servable'],
        description=(
            "Make the orchestrator refuse `true_false` for every node while still serving "
            "the rest. get_node_formatters() unions COMPATIBILITY across a node's DNAs "
            "with no per-node narrowing, so the node keeps advertising a formatter that "
            "cannot be served -- and the Lab builds its menu from that list."
        ),
        edits={
            "backend/app/services/orchestrator.py": (
                # Re-aimed 2026-09-21: this guard now raises `FormatterNotEligible`
                # rather than a bare ValueError, so that the exclusions generator can tell
                # an eligibility refusal from a content crash by TYPE instead of by
                # message text. The plant is unchanged -- same refusal, same place.
                "        if not valid_dnas:\n"
                "            raise FormatterNotEligible(f\"Formatter '{formatter}' is not supported by any DNA for node '{node_id}'\")",
                "        if formatter == 'true_false':\n"
                "            valid_dnas = []  # planted mutation: refuse one advertised formatter\n"
                "        if not valid_dnas:\n"
                "            raise FormatterNotEligible(f\"Formatter '{formatter}' is not supported by any DNA for node '{node_id}'\")",
            )
        },
        command=["backend.app.practice_gen.validation.validate_compat", "--only", "servable"],
        expected_check="§2B (every formatter a node advertises can actually be served)",
        expect_output_contains=["advertises formatter 'true_false'"],
        baseline_must_not_contain=["advertises formatter 'true_false'"],
    ),
    Mutation(
        name="node_dropped_from_check",
        asserts=['per_node_applicability_1H'],
        description=(
            "Stop §1A recording itself on one node while that node's axes still make it "
            "applicable. This is the only mutation that perturbs the harness rather than "
            "the pipeline, because §1H's subject IS the harness's own per-node coverage: "
            "the defect it guards is a check that quietly stops reaching nodes. Before "
            "§1H existed, run_all only unioned executed checks across all 151 nodes, so "
            "one node exercising §1A satisfied the suite and the other 150 could skip it "
            "in silence."
        ),
        edits={
            "backend/app/practice_gen/validation/validate_matrix.py": (
                '            if axis_name != "number_difficulty":\n'
                '                executed.add("§1A")\n',
                '            if axis_name != "number_difficulty":\n'
                '                if node_id != "mat_g1_na_q1_0":  # planted mutation\n'
                '                    executed.add("§1A")\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_matrix", "--node", "mat_g1_na_q1_0"],
        expected_check="§1H (every check a node's composition makes applicable ran on that node)",
        expect_output_contains=["§1H applicability", "mat_g1_na_q1_0"],
        baseline_must_not_contain=["§1H applicability — the node's own composition"],
    ),
    Mutation(
        name="shrinking_node_registry",
        asserts=["census", "census_nodes"],
        description=(
            "Drop every node after the first ten from the registry. Every stage then "
            "checks ten nodes, finds nothing wrong with them, and the suite reports green "
            "on 7% of the tree. Nothing asserted the suite's own size until §7: a total "
            "wipe is caught (pytest exits 5 on an empty collection) but silent shrinkage "
            "was not, in nodes, unit tests, or mutations."
        ),
        edits={
            "backend/app/practice_gen/registry.py": (
                "    result: List[str] = []\n"
                "    for node_id in NODE_TO_DNA:\n",
                "    result: List[str] = []\n"
                "    for node_id in list(NODE_TO_DNA)[:10]:  # planted mutation\n",
            )
        },
        command=["backend.app.practice_gen.validation.validate_census"],
        expected_check="§7 (the suite's own census has not shrunk below its floor)",
        expect_output_contains=["census", "is below the floor"],
        baseline_must_not_contain=["is below the floor"],
    ),
    Mutation(
        name="degenerate_answer_key",
        asserts=['degenerate_answer_key'],
        description=(
            "Key every multiplication-property statement True, which is exactly how "
            "mat_g3_na_q3_1 shipped: 180 of 180 sampled items across the commutative, "
            "associative and distributive task types were True, so a pupil answering "
            "'yes' every time scored 100% without applying any property. §1E checks the "
            "key survives formatting; nothing checked the key was worth having."
        ),
        edits={
            "backend/app/practice_gen/dna/na/multiplication.py": (
                "        holds = rng.random() < 0.5\n",
                "        holds = True  # planted mutation: never generate a false statement\n",
            )
        },
        command=["backend.app.practice_gen.validation.validate_matrix", "--node", "mat_g3_na_q3_1"],
        expected_check="§1I (a true/false item family may not key every sample the same way)",
        expect_output_contains=["degenerate_answer_key", "scores 100%"],
        baseline_must_not_contain=["degenerate_answer_key"],
    ),
    Mutation(
        name="config_bypasses_competency",
        asserts=['config_respects_competency'],
        description=(
            "Remove the §2D refusal so a saved Lab configuration is applied unchecked -- "
            "the state the orchestrator was in until 2026-08-27, when offering "
            "task_type='two_step' on mat_g3_na_q3_1 served 'What is 40 x 10?' against a "
            "competency binding four property types with max_product=90, and the same "
            "route put NOT_YET_KNOWN vocabulary ('737 is 7 hundreds...') into Grade 1. "
            "Every §1A/§1B/§1D bound is enforced on the pipeline path; this one routes "
            "around all of them."
        ),
        edits={
            "backend/app/services/orchestrator.py": (
                "                permitted = _competency_allows(dim, opts)\n",
                "                permitted = list(opts)  # planted mutation: skip the competency gate\n",
            )
        },
        command=["backend.app.practice_gen.validation.validate_compat", "--only", "config"],
        expected_check="§2D (a saved configuration may not serve content outside a node's competency)",
        expect_output_contains=["config_respects_competency", "bypassing curriculum gating"],
        baseline_must_not_contain=["bypassing curriculum gating"],
    ),
    Mutation(
        name="unrenderable_visual_payload",
        asserts=['render_contract_9'],
        description=(
            "Drop `total_value` from the PlaceValueBlocks payload -- a key the React "
            "component reads. It collapses to `undefined` and the block diagram renders "
            "wrong or empty, while every stage that reads TEXT reports PASS. This is the "
            "class the frontend auditor was written for (Bug #56 empty visual, #58 dot at "
            "0 on the number line) and which no gate covered until §9: the auditor was "
            "referenced by zero gates and had been holding 12 critical findings across 4 "
            "nodes -- ClockSet, Calendar, and the FractionModel total_wholes collapse "
            "that is Bug #57."
        ),
        # Planted at the FINAL payload, not at the internal dict. Removing it upstream
        # makes the formatter raise KeyError on its own downstream read -- a crash, which
        # is another stage's finding, not §9's. §9 is about a payload that is BUILT and
        # SERVED while missing a key the component reads.
        #
        # REPOINTED 2026-09-11 for the same reason as `visual_payload_drops_required_key`
        # (see its note): the old plant dropped `total_value` from PlaceValueBlocks, and
        # `PlaceValueBlocksInteractive` reads no such key -- it destructures thousands /
        # hundreds / tens / ones, each with its own default, so the DERIVED contract for
        # that visual type is `required: []` and §9 can enforce nothing on it at all. The
        # mutation survived in the pristine tree at 950bc9a8. GridArea's `shaded` is a
        # bare read in the component and is not required by GridAreaParams, which is the
        # combination §9 exists for; `mat_g2_na_q3_4` serves that payload on the student
        # path at two of §9's three seeds.
        edits={
            "backend/app/practice_gen/formatters/visual/fmt_array_grid.py": (
                '    format_data: dict = {"visual_params": vp}\n',
                '    vp = {k: v for k, v in vp.items() if k != "shaded"}  # planted mutation\n'
                '    format_data: dict = {"visual_params": vp}\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_render",
                 "--node-ids", "mat_g2_na_q3_4"],
        expected_check="§9 (the payload must be renderable by the component the student sees)",
        expect_output_contains=["FAIL render_contract", "shaded"],
        baseline_must_not_contain=["FAIL render_contract"],
    ),
    Mutation(
        name="frontend_component_throws_during_render",
        asserts=["frontend_static_render_12"],
        description=(
            "Make a production-reachable React visual throw during server rendering. "
            "The schema remains valid, so only component execution can detect it."
        ),
        edits={
            "frontend/src/components/VisualSkeletons.jsx": (
                "export function NumberBondInteractive({ params, onAnswer, disabled }) {\n",
                "export function NumberBondInteractive({ params, onAnswer, disabled }) {\n"
                "  throw new Error('planted frontend render throw');\n",
            ),
        },
        command=["tests.frontend_suite"],
        expected_check="§12 (a production React component executes without throwing)",
        expect_output_contains=["FAIL frontend_static_render_12", "component threw"],
        baseline_must_not_contain=["component threw"],
    ),
    Mutation(
        name="frontend_served_balance_scale_throws",
        asserts=["frontend_static_render_12"],
        description=(
            "Make the registered BalanceScale component throw during server rendering. Until "
            "2026-10-21 nothing executed it: the corpus came from ADVERTISED formatters only, "
            "while the student path serves balance_scale unadvertised on mat_g1_na_q3_1, "
            "mat_g2_na_q3_7 and mat_g3_na_q4_2 (30 renders over validate_slots.paths()), and "
            "the intro surface draws its own inline branch in App.jsx. Owner ruling 64: the "
            "corpus draws SERVED formatters too, so this plant must now fail by name."
        ),
        edits={
            "frontend/src/components/VisualSkeletons.jsx": (
                "export function BalanceScaleInteractive({ params }) {\n",
                "export function BalanceScaleInteractive({ params }) {\n"
                "  throw new Error('planted frontend render throw');\n",
            ),
        },
        command=["tests.frontend_suite"],
        expected_check="§12 (the served BalanceScale component executes without throwing; ruling 64)",
        expect_output_contains=["FAIL frontend_static_render_12", "component threw",
                                "BalanceScale"],
        baseline_must_not_contain=["component threw"],
    ),
    Mutation(
        name="frontend_conditional_jump_branch_dropped",
        asserts=["rendered_visual_description_12"],
        description=(
            "Disable NumberLine's equal-jump branch while preserving jump_count and "
            "jump_size in a real payload. The AST classes those reads conditional, so "
            "only rendered structure can distinguish declared jumps from no drawn hops."
        ),
        edits={
            "frontend/src/components/VisualSkeletons.jsx": (
                "  if (params?.jump_count > 0 && params?.jump_size > 0) {\n",
                "  if (false && params?.jump_count > 0 && params?.jump_size > 0) {\n",
            ),
        },
        command=["tests.frontend_suite"],
        expected_check="§12 (rendered structure faithfully represents conditional payload data)",
        expect_output_contains=["FAIL frontend_static_render_12", "equal jumps but rendered 0"],
        baseline_must_not_contain=["equal jumps but rendered 0"],
    ),
    Mutation(
        name="frontend_clock_period_ignored",
        asserts=["rendered_visual_description_12"],
        description=(
            "Force ClockSet's selected period to a.m. even for a read-only p.m. "
            "production payload. The clock still renders and its schema remains valid, "
            "so only value-sensitive rendered evidence can detect the wrong half of day."
        ),
        edits={
            "frontend/src/components/VisualSkeletons.jsx": (
                "    isReadOnly && params.period ? params.period : 'a.m.'\n",
                "    'a.m.'  // planted mutation: ignore the payload's period\n",
            ),
        },
        command=["tests.frontend_suite"],
        expected_check="§12 (ClockSet renders the a.m./p.m. value supplied by its payload)",
        expect_output_contains=["FAIL frontend_static_render_12", "ClockSet period PM is absent"],
        baseline_must_not_contain=["ClockSet period PM is absent"],
    ),
    Mutation(
        name="frontend_shape_board_erases_size",
        asserts=["rendered_visual_description_12"],
        description=(
            "Erase the ShapeBoard dimensions that mat_g1_mg_q1_0's "
            "different-size/different-orientation competency requires. The payload "
            "remains valid, so only inspecting emitted React markup can detect the "
            "same-size figures and the rectangle drawn as a square."
        ),
        edits={
            "frontend/src/components/VisualSkeletons.jsx": (
                "        const shapeWidth = s.type === 'rectangle' ? Math.round(shapeSize * 1.25) : shapeSize;\n"
                "        const shapeHeight = s.type === 'rectangle' ? Math.round(shapeSize * 0.8) : shapeSize;\n",
                "        const shapeWidth = 50;  // planted mutation\n"
                "        const shapeHeight = 50;\n",
            ),
        },
        command=["tests.frontend_suite"],
        expected_check="§12 (ShapeBoard markup preserves MATATAG size and orientation)",
        expect_output_contains=["FAIL frontend_static_render_12",
                                "Grade 1 shape identification lost its three rendered sizes",
                                "Grade 1 rectangle was drawn as a square"],
        baseline_must_not_contain=["Grade 1 shape identification lost its three rendered sizes"],
    ),
    Mutation(
        name="frontend_shape_board_erases_orientation",
        asserts=["rendered_visual_description_12"],
        description=(
            "Force every ShapeBoard figure upright while leaving orientation_deg "
            "intact in the payload. The rendered-markup check must catch the mismatch."
        ),
        edits={
            "frontend/src/components/VisualSkeletons.jsx": (
                "              transform: `rotate(${s.orientation_deg || 0}deg) ${isHighlighted ? 'scale(1.3)' : 'scale(1)'}`,\n",
                "              transform: `rotate(0deg) ${isHighlighted ? 'scale(1.3)' : 'scale(1)'}`,  // planted mutation\n",
            ),
        },
        command=["tests.frontend_suite"],
        expected_check="§12 (ShapeBoard markup preserves MATATAG orientation)",
        expect_output_contains=["FAIL frontend_static_render_12",
                                "Grade 1 shape identification lost its three rendered orientations"],
        baseline_must_not_contain=["Grade 1 shape identification lost its three rendered orientations"],
    ),
    Mutation(
        name="frontend_description_omits_drawn_element",
        asserts=["rendered_visual_description_12"],
        description=(
            "Leave NumberLine's jump marks in the emitted markup but make the shared "
            "describer omit them. A describer that silently drops drawn structure would "
            "manufacture false confidence in every Phase-2 packet consuming it."
        ),
        edits={
            "frontend/src/staticRenderEvidence.jsx": (
                "  for (const el of document.querySelectorAll('[data-pgen-role]')) {\n",
                "  for (const el of document.querySelectorAll("
                "'[data-pgen-role]:not([data-pgen-role=\"number-line-jump\"])')) {\n",
            ),
        },
        command=["tests.frontend_suite"],
        expected_check="§12 (render-derived descriptions include drawn structural elements)",
        expect_output_contains=["FAIL frontend_static_render_12", "equal jumps but rendered 0"],
        baseline_must_not_contain=["equal jumps but rendered 0"],
    ),
    Mutation(
        name="frontend_description_dedups_repeated_text",
        asserts=["rendered_visual_description_12"],
        description=(
            "Make the shared describer keep only the first occurrence of each rendered "
            "string again -- how mat_g1_dp_q3_3's pictograph rows with equal counts "
            "(roses 5, sunflowers 5) vanished from the packet description, and two blind "
            "reviewers from two model families failed rows that were drawn."
        ),
        edits={
            "frontend/src/staticRenderEvidence.jsx": (
                "    if (text) labels.push(text);\n",
                "    if (text && !labels.includes(text)) labels.push(text);  // planted dedup\n",
            ),
        },
        command=["tests.frontend_suite"],
        expected_check="§12 (render-derived descriptions keep every rendered text node, repeats included)",
        expect_output_contains=["FAIL frontend_static_render_12", "but the markup renders it"],
        baseline_must_not_contain=["but the markup renders it"],
    ),
    Mutation(
        name="frontend_visual_degenerates_to_empty_box",
        asserts=["frontend_static_render_12"],
        description=(
            "Replace a production-reachable visual with an empty div. It does not throw "
            "and its payload remains schema-valid, but the pupil sees an empty box."
        ),
        edits={
            "frontend/src/components/VisualSkeletons.jsx": (
                "export function NumberBondInteractive({ params, onAnswer, disabled }) {\n",
                "export function NumberBondInteractive({ params, onAnswer, disabled }) {\n"
                "  return <div />;  // planted degenerate visual\n",
            ),
        },
        command=["tests.frontend_suite"],
        expected_check="§12 (a rendered visual is non-degenerate)",
        expect_output_contains=["FAIL frontend_static_render_12", "degenerate empty box"],
        baseline_must_not_contain=["degenerate empty box"],
    ),
    Mutation(
        name="frontend_render_artifact_outlives_source",
        asserts=["frontend_artifact_fresh_12"],
        description=(
            "Edit a rendered component after the static-render suite has published its "
            "result. The Python gate must refuse stale evidence rather than treating a "
            "past render as proof of current source."
        ),
        edits={
            "frontend/src/components/VisualSkeletons.jsx": (
                "import React, { useState, useEffect, useRef } from 'react';\n",
                "import React, { useState, useEffect, useRef } from 'react';\n"
                "// planted source drift after evidence publication\n",
            ),
        },
        command=["backend.app.practice_gen.validation.validate_render", "--artifact-only"],
        expected_check="§12 (frontend evidence is bound to the current input digest)",
        expect_output_contains=["FAIL frontend_static_render_12", "evidence is stale"],
        baseline_must_not_contain=["evidence is stale"],
    ),
    Mutation(
        name="frontend_onanswer_disagrees_with_key",
        asserts=["frontend_answer_roundtrip_13"],
        description=(
            "Shift the value NumberBond emits after a correct typed interaction. The "
            "component still renders and the backend key is still valid, but the UI and "
            "shared answer comparator now disagree."
        ),
        edits={
            "frontend/src/components/VisualSkeletons.jsx": (
                "        onAnswer(parseInt(val, 10));\n",
                "        onAnswer(parseInt(val, 10) + 1);  // planted emission drift\n",
            ),
        },
        command=["tests.frontend_suite"],
        expected_check="§13 (onAnswer emitted value is accepted by answers_match)",
        expect_output_contains=["FAIL frontend_answer_roundtrip_13", "emitted"],
        baseline_must_not_contain=["FAIL frontend_answer_roundtrip_13"],
    ),
    Mutation(
        name="frontend_roundtrip_coverage_silently_narrowed",
        asserts=["frontend_answer_roundtrip_13"],
        description=(
            "Stop requiring the consumed round-trip case IDs to equal every interactive "
            "case in the rendered corpus. One valid interaction would then let all other "
            "component emissions disappear while §13 still reports PASS."
        ),
        edits={
            "backend/app/practice_gen/validation/validate_render.py": (
                "            or actual_roundtrip_ids != expected_roundtrip_ids):\n",
                "            or False):  # planted mutation: a nonempty subset is enough\n",
            )
        },
        command=["pytest", "tests/unit/test_frontend_artifact_completeness.py::test_pruned_roundtrip_artifact_fails", "-q"],
        expected_check="§13 (every interactive rendered case has exactly one round trip)",
        expect_output_contains=["test_pruned_roundtrip_artifact_fails", "failed"],
        baseline_must_not_contain=["test_pruned_roundtrip_artifact_fails && failed"],
    ),
    Mutation(
        name="frontend_duplicate_mode_hides_missing_mode",
        asserts=["frontend_static_render_12"],
        description=(
            "Stop requiring exactly one active and one disabled render per case. Duplicate "
            "active outcomes could then preserve the total count while disabled behavior "
            "was never executed."
        ),
        edits={
            "backend/app/practice_gen/validation/validate_render.py": (
                "    if len(case_modes) != artifact.get(\"cases_executed\", 0) or invalid_modes:\n",
                "    if False:  # planted mutation: duplicate modes may hide a missing mode\n",
            )
        },
        command=["pytest", "tests/unit/test_frontend_artifact_completeness.py::test_duplicate_modes_cannot_hide_an_unrendered_mode", "-q"],
        expected_check="§12 (each rendered case executes active and disabled exactly once)",
        expect_output_contains=["test_duplicate_modes_cannot_hide_an_unrendered_mode", "failed"],
        baseline_must_not_contain=["test_duplicate_modes_cannot_hide_an_unrendered_mode && failed"],
    ),
    # ── The hint contract (2026-09-25): one planted defect per behaviour fixed. ──
    # Each drives ONE parametrized node (or one wiring test) of
    # tests/unit/test_hint_contract.py and must be caught by the named DIMENSION,
    # which is the "[dimension]" marker in the failure -- a plant caught by a
    # different dimension proves the wrong thing.
    Mutation(
        name='hint_calendar_counts_exclusively',
        asserts=['hint_contract_arithmetic'],
        description=(
            "Drop the '+ 1' from the calendar's inclusive count, restoring the chain that "
            "told every Grade 2 pupil 'Subtract: 27 - 24 = 4 days' beside a correct "
            'answer (mat_g2_mg_q4_0, 23 of 23). The answer is untouched, so only a check '
            "that reads the hint's own equation can see it."
        ),
        edits={
            'backend/app/practice_gen/dna/mg/calendar.py': (
                                                               '            fill("{end} - {start} + 1 = {days} {count_noun}.", _src=(\'task_type\',), end=S(end, "value:end_date"), start=S(start, "value:target_date"), days=derived(days, src=(\'end_date\', \'target_date\',), why="arithmetic"), count_noun=S(count_noun(days, \'days\'), E((count_noun(1, \'days\'), \'days\'), "the noun or its singular (dna.base.count_noun)"), src=(\'end_date\', \'target_date\',))),\n',
                                                               '            fill("{end} - {start} = {days} {count_noun}.", _src=(\'task_type\',), end=S(end, "value:end_date"), start=S(start, "value:target_date"), days=derived(days, src=(\'end_date\', \'target_date\',), why="arithmetic"), count_noun=S(count_noun(days, \'days\'), E((count_noun(1, \'days\'), \'days\'), "the noun or its singular (dna.base.count_noun)"), src=(\'end_date\', \'target_date\',))),  # planted mutation\n',
                                                           )
        },
        command=["backend.app.practice_gen.validation.validate_hint_contract", "--node-ids", "mat_g2_mg_q4_0"],
        expected_check='§16 hint contract (hint_contract_arithmetic)',
        expect_output_contains=['FAIL hint_contract_arithmetic (', 'mat_g2_mg_q4_0: seed'],
        baseline_must_not_contain=['FAIL hint_contract_arithmetic'],
    ),
    Mutation(
        name='hint_counting_backward_subtracts_upward',
        asserts=['hint_contract_arithmetic'],
        description=(
            "Restore 'later − earlier = |difference|', which printed '19 − 20 = 1' on "
            'every backward count (mat_g1_na_q1_0).'
        ),
        edits={
            # RE-ANCHORED 2026-10-10 (H5): the hint is now a slots.fill; the plant restores the
            # same 'later − earlier = |difference|' defect through its slots.
            'backend/app/practice_gen/dna/na/counting.py': (
                '             bigger=S(bigger, E((sequence[0], sequence[1]), "the first two terms"), src=("sequence",)),\n             smaller=S(smaller, E((sequence[0], sequence[1]), "the first two terms"), src=("sequence",)),\n             diff=S(bigger - smaller, "value:skip_by")),\n',
                '             bigger=S(sequence[1], E((sequence[0], sequence[1]), "the first two terms"), src=("sequence",)),\n             smaller=S(sequence[0], E((sequence[0], sequence[1]), "the first two terms"), src=("sequence",)),\n             diff=S(abs(sequence[1] - sequence[0]), "value:skip_by")),  # planted mutation\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_hint_contract", "--node-ids", "mat_g1_na_q1_0"],
        expected_check='§16 hint contract (hint_contract_arithmetic)',
        expect_output_contains=['FAIL hint_contract_arithmetic (', 'mat_g1_na_q1_0: seed'],
        baseline_must_not_contain=['FAIL hint_contract_arithmetic'],
    ),
    Mutation(
        name='hint_missing_number_inverts_a_take_away',
        asserts=['hint_contract_arithmetic'],
        description=(
            "Send 'a − ___ = r' through the inverse-operation branch again, which printed "
            "'12 + 20 = 8' beside a correct key (mat_g1_na_q3_1)."
        ),
        edits={
            'backend/app/practice_gen/dna/na/missing_number.py': (
                '        if op in ("subtraction", "division"):\n',
                '        if False:  # planted mutation\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_hint_contract", "--node-ids", "mat_g1_na_q3_1"],
        expected_check='§16 hint contract (hint_contract_arithmetic)',
        expect_output_contains=['FAIL hint_contract_arithmetic (', 'mat_g1_na_q3_1: seed'],
        baseline_must_not_contain=['FAIL hint_contract_arithmetic'],
    ),
    Mutation(
        name='hint_even_odd_quotient_is_zero',
        asserts=['hint_contract_arithmetic'],
        description=(
            'Zero the even/odd quotient, the shape of the defect where a missing `result` '
            "defaulted to 0 and every item read '2 × 0 = 0 ... 82 ÷ 2 = 0' "
            '(mat_g2_na_q3_8, 22 of 22).'
        ),
        edits={
            'backend/app/practice_gen/dna/na/division.py': (
                '        half, left = divmod(n, 2)\n',
                '        half, left = 0, n % 2  # planted mutation\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_hint_contract", "--node-ids", "mat_g2_na_q3_8"],
        expected_check='§16 hint contract (hint_contract_arithmetic)',
        expect_output_contains=['FAIL hint_contract_arithmetic (', 'mat_g2_na_q3_8: seed'],
        baseline_must_not_contain=['FAIL hint_contract_arithmetic'],
    ),
    Mutation(
        name='hint_property_item_gets_product_chain',
        asserts=['hint_contract_arithmetic'],
        description=(
            "Let property items fall through to the product chain, which told pupils 'The "
            "product of 5 × 6 = 6' (mat_g3_na_q3_1, 20 of 20)."
        ),
        edits={
            'backend/app/practice_gen/dna/na/multiplication.py': (
                '    if values.get("task_type") in ("commutative", "associative", "distributive"):\n        return _property_hints(values)\n',
                '    if False:  # planted mutation\n        return _property_hints(values)\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_hint_contract", "--node-ids", "mat_g3_na_q3_1"],
        expected_check='§16 hint contract (hint_contract_arithmetic)',
        expect_output_contains=['FAIL hint_contract_arithmetic (', 'mat_g3_na_q3_1: seed'],
        baseline_must_not_contain=['FAIL hint_contract_arithmetic'],
    ),
    Mutation(
        name='fraction_hints_ignore_subtraction',
        asserts=['hint_contract_stated_result'],
        description=(
            'Restore the single hardcoded-addition branch in fractions.generate_hints. '
            'The final line still prints the real result_num, so a subtraction item is '
            "walked through 'Add only the numerators' to an intermediate its own last "
            'line denies -- the chain a blind reviewer found on mat_g3_na_q4_7 seed 44 '
            '(steps compute 3/6, final line asserts 1/6). Re-pointed on 2026-09-25 from '
            'the retired fractions-only gate to the tree-wide hint contract.'
        ),
        edits={
            'backend/app/practice_gen/dna/na/fractions.py': (
                '    if r_num == a_num + b_num:\n',
                '    if True:  # planted mutation: every item gets addition guidance\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_hint_contract", "--node-ids", "mat_g3_na_q4_7"],
        expected_check='§16 hint contract (hint_contract_stated_result)',
        expect_output_contains=['FAIL hint_contract_stated_result (', 'mat_g3_na_q4_7: seed'],
        baseline_must_not_contain=['FAIL hint_contract_stated_result'],
    ),
    Mutation(
        name='hint_pattern_blank_ignores_declared_position',
        asserts=['hint_contract_stated_answer'],
        description=(
            "Make the pattern formatter ignore the DNA's declared missing_index again, so "
            "it blanks the last shown term and keys that, while the hints conclude 'The "
            "answer is 10' on an item keyed 1 (mat_g1_na_q3_6)."
        ),
        edits={
            'backend/app/practice_gen/formatters/visual/fmt_pattern_sequence.py': (
                '        elif "missing_index" in ctx.values:\n',
                '        elif False:  # planted mutation\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_hint_contract", "--node-ids", "mat_g1_na_q3_6"],
        expected_check='§16 hint contract (hint_contract_stated_answer)',
        expect_output_contains=['FAIL hint_contract_stated_answer (', 'mat_g1_na_q3_6: seed'],
        baseline_must_not_contain=['FAIL hint_contract_stated_answer'],
    ),
    Mutation(
        name='hint_scale_reading_unsnapped',
        asserts=['hint_contract_stated_answer'],
        description=(
            "State the DNA's raw value instead of the reading the instrument draws: the "
            "scale shows 30 g and the hint says 'The mass shown is 31 g' (mat_g3_mg_q2_0 "
            'seed 43).'
        ),
        edits={
            'backend/app/practice_gen/dna/mg/mass_capacity.py': (
                '    reading = _scale_for(int(values["value"]))[0]\n',
                '    reading = values["value"]  # planted mutation\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_hint_contract", "--node-ids", "mat_g3_mg_q2_0"],
        expected_check='§16 hint contract (hint_contract_stated_answer)',
        expect_output_contains=['FAIL hint_contract_stated_answer (', 'mat_g3_mg_q2_0: seed'],
        baseline_must_not_contain=['FAIL hint_contract_stated_answer'],
    ),
    Mutation(
        name='hint_balance_blank_ignores_declared_position',
        asserts=['hint_contract_open_equation'],
        description=(
            "Make the balance scale ignore missing_number's declared blank_position "
            "again: it serves '9 + ? = 20' (answer 11) beside hints that restate '___ + "
            "11 = 20'. Every closed equation is true; only the open equation filled with "
            'the served answer is false.'
        ),
        edits={
            'backend/app/practice_gen/formatters/visual/fmt_balance_scale.py': (
                '    if vals.get("blank_position") in _POSITION_TO_TARGET:\n',
                '    if False:  # planted mutation\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_hint_contract", "--node-ids", "mat_g1_na_q3_1"],
        expected_check='§16 hint contract (hint_contract_open_equation)',
        expect_output_contains=['FAIL hint_contract_open_equation (', 'mat_g1_na_q3_1: seed'],
        baseline_must_not_contain=['FAIL hint_contract_open_equation'],
    ),
    Mutation(
        name='hint_ordering_always_ascending',
        asserts=['hint_contract_direction'],
        description=(
            'Ignore the declared sort direction, restoring ascending hints on descending '
            'items (mat_g1_na_q2_0, 17 of 17).'
        ),
        edits={
            'backend/app/practice_gen/dna/na/comparing_ordering.py': (
                '        descending = values["direction"] == "descending"\n',
                '        descending = False  # planted mutation\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_hint_contract", "--node-ids", "mat_g1_na_q2_0"],
        expected_check='§16 hint contract (hint_contract_direction)',
        expect_output_contains=['FAIL hint_contract_direction (', 'mat_g1_na_q2_0: seed'],
        baseline_must_not_contain=['FAIL hint_contract_direction'],
    ),
    Mutation(
        name='hint_division_multiplies_remainder_answer',
        asserts=['hint_contract_remainder'],
        description=(
            "Let division.generate_hints do arithmetic on a remainder item's stored "
            "answer string again -- the live defect where mat_g3_na_q4_3 served "
            "'8 × 6 R 3 = 6 R 36 R 36 R ...' (seeds 45, 47, 52, 600). `arithmetic` "
            "does not parse 'R', so only the remainder dimension catches it."
        ),
        edits={
            'backend/app/practice_gen/dna/na/division.py': (
                '    if isinstance(result, str):\n        q_int, r_int = divmod(a, b)\n',
                '    if False:  # planted mutation\n        q_int, r_int = divmod(a, b)\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_hint_contract", "--node-ids", "mat_g3_na_q4_3"],
        expected_check='§16 hint contract (hint_contract_remainder)',
        expect_output_contains=['FAIL hint_contract_remainder (', 'mat_g3_na_q4_3: seed'],
        baseline_must_not_contain=['FAIL hint_contract_remainder'],
    ),
    Mutation(
        name='hint_multiplication_swaps_group_roles',
        asserts=['hint_contract_roles'],
        description=(
            "Restore the multiplication hint that said '{a} groups of {b}' while the next "
            "line and every stem say '{b} groups of {a}' -- the live defect where "
            "mat_g2_na_q3_1 seed 42 hinted '2 equal jumps of 5' as '5 groups of 2'. Every "
            "equation stays true, so only the roles dimension detects it."
        ),
        edits={
            'backend/app/practice_gen/dna/na/multiplication.py': (
                                                                     '    hints.append(fill("We need to {mul_phrase} {b} {count_noun}.", mul_phrase=S(mul_phrase, "fill"), b=S(b, "value:b"), count_noun=S(count_noun(b, f\'{times_phrase} {a}\'), E((count_noun(1, f\'{times_phrase} {a}\'), f\'{times_phrase} {a}\'), "the phrase or its singular (dna.base.count_noun)"), src=(\'b\', \'a\',))))\n',
                                                                     '    hints.append(fill("We need to {mul_phrase} {a} {count_noun}.", mul_phrase=S(mul_phrase, "fill"), a=S(a, "value:a"), count_noun=S(count_noun(a, f\'{times_phrase} {b}\'), E((count_noun(1, f\'{times_phrase} {b}\'), f\'{times_phrase} {b}\'), "the phrase or its singular (dna.base.count_noun)"), src=(\'b\', \'a\',))))  # planted mutation\n',
                                                                 )
        },
        command=["backend.app.practice_gen.validation.validate_hint_contract", "--node-ids", "mat_g2_na_q3_1"],
        expected_check='§16 hint contract (hint_contract_roles)',
        expect_output_contains=['FAIL hint_contract_roles (', 'mat_g2_na_q3_1: seed'],
        baseline_must_not_contain=['FAIL hint_contract_roles'],
    ),
    Mutation(
        name='array_grid_swaps_group_roles',
        asserts=['hint_contract_roles'],
        description=(
            "Restore fmt_array_grid's rows = groups, which drew and stated 'Shade 10 "
            "groups of 4' while the hints taught '4 groups of 10' (mat_g2_na_q3_0 seeds "
            "44, 46, 49, 51, 55, 57). A second code path for the same role convention: "
            "fixing the DNA hint alone left this one."
        ),
        edits={
            'backend/app/practice_gen/formatters/visual/fmt_array_grid.py': (
                '        rows = ctx.values["n"]\n        cols = ctx.values["groups"]\n',
                '        rows = ctx.values["groups"]  # planted mutation\n        cols = ctx.values["n"]\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_hint_contract", "--node-ids", "mat_g2_na_q3_0"],
        expected_check='§16 hint contract (hint_contract_roles)',
        expect_output_contains=['FAIL hint_contract_roles (', 'mat_g2_na_q3_0: seed'],
        baseline_must_not_contain=['FAIL hint_contract_roles'],
    ),
    Mutation(
        name='hint_fraction_order_gets_addition_chain',
        asserts=['hint_contract_operation'],
        description=(
            "Disable fractions.generate_hints' ordering branch, restoring the live "
            "defect where every fraction-ordering item taught addition instead. The "
            "addition equations remain arithmetically true and their intermediate "
            "fraction agrees with their own final line, so only the operation "
            "dimension detects that the hints teach a different task from the stem."
        ),
        edits={
            'backend/app/practice_gen/dna/na/fractions.py': (
                '    if operation == "order":\n        sequence = values.get("sequence") or []\n',
                '    if False:  # planted mutation: ordering falls into addition hints\n        sequence = values.get("sequence") or []\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_hint_contract", "--node-ids", "mat_g2_na_q4_5"],
        expected_check='§16 hint contract (hint_contract_operation)',
        expect_output_contains=['FAIL hint_contract_operation (', 'mat_g2_na_q4_5: seed'],
        baseline_must_not_contain=['FAIL hint_contract_operation'],
    ),
    Mutation(
        name='time_options_follow_hash_seed',
        asserts=['packet_cross_process_determinism'],
        description=(
            "Restore unordered set iteration while building time-string distractors. "
            "The mathematical options stay identical, but their order changes between "
            "Python processes, making judgment packet digests and review freshness flap."
        ),
        edits={
            'backend/app/practice_gen/dna/mg/time_reading.py': (
                '                distractors = sorted(\n                    s for s in {\n                        _fmt_time(off_hour1, 0, end_period if use_ampm else None),\n',
                '                distractors = list(  # planted mutation: hash-order leaks\n                    s for s in {\n                        _fmt_time(off_hour1, 0, end_period if use_ampm else None),\n',
            )
        },
        command=["pytest", 'tests/unit/test_phase_d_regressions.py::test_time_options_are_stable_across_python_hash_seeds', "-q"],
        expected_check='packet determinism (packet_cross_process_determinism)',
        expect_output_contains=['test_time_options_are_stable_across_python_hash_seeds', "failed"],
        baseline_must_not_contain=['test_time_options_are_stable_across_python_hash_seeds && failed'],
    ),
    Mutation(
        name='clock_payload_drops_period',
        asserts=['visual_payload'],
        description=(
            "Drop the a.m./p.m. period from ClockSet's payload. The answer options and "
            "hint still say p.m., but the React clock has no fact from which to render "
            "that half of day; §1G must reject the picture/key disagreement."
        ),
        edits={
            'backend/app/practice_gen/formatters/visual/fmt_clock.py': (
                '    if period is not None:\n        visual_params["period"] = period\n',
                '    if False:  # planted mutation: period omitted from the visual\n        visual_params["period"] = period\n',
            )
        },
        command=["pytest", 'tests/unit/test_phase_d_regressions.py::test_clock_period_is_in_the_payload_and_checked_by_visual_invariant', "-q"],
        expected_check='§1G visual payload (ClockSet period agrees with its key)',
        expect_output_contains=['test_clock_period_is_in_the_payload_and_checked_by_visual_invariant', "failed"],
        baseline_must_not_contain=['test_clock_period_is_in_the_payload_and_checked_by_visual_invariant && failed'],
    ),
    Mutation(
        name='calendar_draws_unrelated_month',
        asserts=['visual_payload'],
        description=(
            "Stop aligning a month-word-problem payload to the first month named in its "
            "stem. The arithmetic key stays correct while the calendar draws a different "
            "month, a picture/text contradiction only §1G can see."
        ),
        edits={
            'backend/app/practice_gen/dna/mg/calendar.py': (
                '            vp["month"] = idx + 1\n',
                '            pass  # planted mutation: keep unrelated random month\n',
            )
        },
        command=["pytest", 'tests/unit/test_phase_d_regressions.py::test_calendar_problem_draws_the_month_named_in_its_stem[44-3]', "-q"],
        expected_check='§1G visual payload (Calendar month agrees with its stem)',
        expect_output_contains=['test_calendar_problem_draws_the_month_named_in_its_stem[44-3]', "failed"],
        baseline_must_not_contain=['test_calendar_problem_draws_the_month_named_in_its_stem[44-3] && failed'],
    ),
    Mutation(
        name='hint_length_compare_always_longer',
        asserts=['hint_contract_direction'],
        description=(
            "Always conclude 'The longer ... is <answer>', which named the shorter length "
            "as the longer one on every 'which is shorter?' item (mat_g2_mg_q2_0)."
        ),
        edits={
            'backend/app/practice_gen/dna/mg/length_measurement.py': (
                                                                         '            fill("The {comparison} {measure} is {answer} {count_noun}.", _src=(\'task_type\',), comparison=S(comparison, "value:comparison"), measure=S(measure, E(("distance", "length"), "the two compare measures"), src=(\'task_type\',)), answer=S(answer, "value:answer"), count_noun=S(count_noun(answer, unit_words), E((count_noun(1, unit_words), unit_words), "the unit word or its singular (dna.base.count_noun)"), src=(\'unit\',))),\n',
                                                                         '            fill("The longer {measure} is {answer} {count_noun}.", _src=(\'task_type\',), comparison=S(comparison, "value:comparison"), measure=S(measure, E(("distance", "length"), "the two compare measures"), src=(\'task_type\',)), answer=S(answer, "value:answer"), count_noun=S(count_noun(answer, unit_words), E((count_noun(1, unit_words), unit_words), "the unit word or its singular (dna.base.count_noun)"), src=(\'unit\',))),  # planted mutation\n',
                                                                     )
        },
        command=["backend.app.practice_gen.validation.validate_hint_contract", "--node-ids", "mat_g2_mg_q2_0"],
        expected_check='§16 hint contract (hint_contract_direction)',
        expect_output_contains=['FAIL hint_contract_direction (', 'mat_g2_mg_q2_0: seed'],
        baseline_must_not_contain=['FAIL hint_contract_direction'],
    ),
    Mutation(
        name='hint_length_unit_ignores_item_unit',
        asserts=['hint_contract_unit'],
        description=(
            'Label every comparison in centimetres, the defect where a metre item was '
            "explained in 'centimeter (cm)' (mat_g2_mg_q2_0, 7 of 19)."
        ),
        edits={
            'backend/app/practice_gen/dna/mg/length_measurement.py': (
                '        unit_word = _unit_word(values["unit"])\n        unit_words = _unit_words(values["unit"])\n        measure = "distance" if task_type == "compare_distance" else "length"\n',
                '        unit_word = cm_label  # planted mutation\n        unit_words = unit_plural["cm"]  # planted mutation\n        measure = "distance" if task_type == "compare_distance" else "length"\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_hint_contract", "--node-ids", "mat_g2_mg_q2_0"],
        expected_check='§16 hint contract (hint_contract_unit)',
        expect_output_contains=['FAIL hint_contract_unit (', 'mat_g2_mg_q2_0: seed'],
        baseline_must_not_contain=['FAIL hint_contract_unit'],
    ),
    Mutation(
        name='hint_elapsed_time_gets_clock_chain',
        asserts=['hint_contract_medium'],
        description=(
            'Give elapsed-time items the clock-hand chain again: timetables, day spans '
            'and word problems told to read a clock that is not there (mat_g2_mg_q4_2, 20 '
            'of 27).'
        ),
        edits={
            'backend/app/practice_gen/dna/mg/time_reading.py': (
                '    if values.get("task_type") == "elapsed_time":\n        return _elapsed_hints(values)\n',
                '    if False:  # planted mutation\n        return _elapsed_hints(values)\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_hint_contract", "--node-ids", "mat_g2_mg_q4_2"],
        expected_check='§16 hint contract (hint_contract_medium)',
        expect_output_contains=['FAIL hint_contract_medium (', 'mat_g2_mg_q4_2: seed'],
        baseline_must_not_contain=['FAIL hint_contract_medium'],
    ),
    Mutation(
        name='hint_mass_estimate_gets_reading_chain',
        asserts=['hint_contract_medium'],
        description=(
            "Let estimation items fall through to the scale-reading chain: 'Read the "
            "scale' on a text item with no scale (mat_g3_mg_q2_1)."
        ),
        edits={
            'backend/app/practice_gen/dna/mg/mass_capacity.py': (
                '    if task_type == "estimate":\n        # Until 2026-09-25 an estimate item fell through',
                '    if False:  # planted mutation\n        # Until 2026-09-25 an estimate item fell through',
            )
        },
        command=["backend.app.practice_gen.validation.validate_hint_contract", "--node-ids", "mat_g3_mg_q2_1"],
        expected_check='§16 hint contract (hint_contract_medium)',
        expect_output_contains=['FAIL hint_contract_medium (', 'mat_g3_mg_q2_1: seed'],
        baseline_must_not_contain=['FAIL hint_contract_medium'],
    ),
    Mutation(
        name='hint_ones_column_says_write',
        asserts=['hint_contract_response'],
        description=(
            "Restore 'Write N in the ones place' on the chain that also serves set-the- "
            'blocks items, where the pupil builds rather than writes.'
        ),
        edits={
            'backend/app/practice_gen/dna/na/addition.py': (
                                                               '        hints.append(fill("Add the ones: {ones_a} + {ones_b} = {ones_sum}. Keep {ones_sum} in the ones place.", ones_a=derived(ones_a, src=("a",), why="arithmetic"), ones_b=derived(ones_b, src=("b",), why="arithmetic"), ones_sum=derived(ones_sum, src=("a", "b"), why="arithmetic")))\n',
                                                               '        hints.append(fill("Add the ones: {ones_a} + {ones_b} = {ones_sum}. Write {ones_sum} in the ones place.", ones_a=derived(ones_a, src=("a",), why="arithmetic"), ones_b=derived(ones_b, src=("b",), why="arithmetic"), ones_sum=derived(ones_sum, src=("a", "b"), why="arithmetic")))  # planted mutation\n',
                                                           )
        },
        command=["backend.app.practice_gen.validation.validate_hint_contract", "--node-ids", "mat_g1_na_q2_6"],
        expected_check='§16 hint contract (hint_contract_response)',
        expect_output_contains=['FAIL hint_contract_response (', 'mat_g1_na_q2_6: seed'],
        baseline_must_not_contain=['FAIL hint_contract_response'],
    ),
    Mutation(
        name='hint_decompose_says_write',
        asserts=['hint_contract_response'],
        description=(
            "Restore 'Write the expanded form of 10' on the build-it-with-blocks item "
            '(mat_g1_na_q2_3).'
        ),
        edits={
            'backend/app/practice_gen/dna/na/place_value.py': (
                                                                  '        fill("Break {number} into parts by {pv_phrase}: {exp_form}.", number=S(number, "value:number"), pv_phrase=S(pv_phrase, "fill"), exp_form=S(exp_form, "value:expanded_form")),\n',
                                                                  '        fill("Write the {ef_phrase} of {number}: {exp_form}.", ef_phrase=derived(ef_phrase), number=S(number, "value:number"), exp_form=S(exp_form, "value:expanded_form")),  # planted mutation\n',
                                                              )
        },
        command=["backend.app.practice_gen.validation.validate_hint_contract", "--node-ids", "mat_g1_na_q2_3"],
        expected_check='§16 hint contract (hint_contract_response)',
        expect_output_contains=['FAIL hint_contract_response (', 'mat_g1_na_q2_3: seed'],
        baseline_must_not_contain=['FAIL hint_contract_response'],
    ),
    Mutation(
        name='hint_contract_visual_left_unclassified',
        asserts=['hint_contract_visuals_classified'],
        description=(
            'Drop a visual schema from the classification, the shape of a NEW visual type '
            'arriving unclassified. The medium dimension would silently not cover it; the '
            'classification check must fail by name.'
        ),
        edits={
            'backend/app/practice_gen/hint_contract.py': (
                '    "EmojiPictorial", "FillInTable", "FractionModel",\n',
                '    "FillInTable", "FractionModel",  # planted mutation\n',
            )
        },
        command=["pytest", 'tests/unit/test_hint_contract.py::test_every_visual_schema_is_classified', "-q"],
        expected_check='§0 hint contract (hint_contract_visuals_classified)',
        expect_output_contains=['test_every_visual_schema_is_classified', "failed", *['EmojiPictorial']],
        baseline_must_not_contain=['test_every_visual_schema_is_classified && failed'],
    ),
    Mutation(
        name='hint_contract_not_enforced_at_serving',
        asserts=['hint_contract_enforced_at_serving'],
        description=(
            'Remove the enforcement call from apply_formatter. The per-node gate would '
            "still pass on today's content; only the wiring test notices that production "
            'stopped refusing contradicting chains.'
        ),
        edits={
            'backend/app/practice_gen/adapter.py': (
                '    enforce_hint_contract(problem, formatter_name)\n',
                '    pass  # planted mutation\n',
            )
        },
        command=["pytest", 'tests/unit/test_hint_contract.py::test_serving_path_enforces_the_contract', "-q"],
        expected_check='§0 hint contract (hint_contract_enforced_at_serving)',
        expect_output_contains=['test_serving_path_enforces_the_contract', "failed", *['test_serving_path_enforces_the_contract']],
        baseline_must_not_contain=['test_serving_path_enforces_the_contract && failed'],
    ),
    Mutation(
        name='hint_generation_failure_swallowed',
        asserts=['hint_generation_fails_loud'],
        description=(
            "Swallow a hint builder's exception and serve the item hintless -- the "
            'fallback that hid five KeyError-raising hint builders until 2026-09-25.'
        ),
        edits={
            'backend/app/practice_gen/generators/base_generator.py': (
                '            raise HintGenerationError(\n                f"{dna.concept}.generate_hints failed',
                '            hints = []  # planted mutation\n            if False: raise HintGenerationError(\n                f"{dna.concept}.generate_hints failed',
            )
        },
        command=["pytest", 'tests/unit/test_hint_contract.py::test_hint_generation_failure_is_loud', "-q"],
        expected_check='§0 hint contract (hint_generation_fails_loud)',
        expect_output_contains=['test_hint_generation_failure_is_loud', "failed", *['test_hint_generation_failure_is_loud']],
        baseline_must_not_contain=['test_hint_generation_failure_is_loud && failed'],
    ),
    Mutation(
        name='hint_addition_property_reads_result',
        asserts=['hint_generation_fails_loud', 'hint_contract_unrendered_16'],
        description=(
            "Send commutative items back to the chain that reads values['result'], which "
            'they never set: KeyError, swallowed until 2026-09-25, so every such item was '
            'served hintless (mat_g1_na_q1_8). Now the item must fail by name.'
        ),
        edits={
            'backend/app/practice_gen/dna/na/addition.py': (
                '    if values.get("task_type") in ("commutative", "associative"):\n        return _property_hints(values)\n',
                '    if False:  # planted mutation\n        return _property_hints(values)\n',
            )
        },
        # RE-ANCHORED 2026-10-10 (H5, ruling 30) from the retired unit sweep to §16, which
        # names a seed whose render raises as `hint_contract_unrendered_16`.
        command=["backend.app.practice_gen.validation.validate_hint_contract", "--node-ids", "mat_g1_na_q1_8"],
        expected_check='§16 hint contract (hint_generation_fails_loud, hint_contract_unrendered_16)',
        expect_output_contains=['FAIL hint_contract_unrendered_16 (', 'generate_hints failed'],
        baseline_must_not_contain=['FAIL hint_contract_unrendered_16'],
    ),
    Mutation(
        name='property_false_statement_can_be_true',
        asserts=['property_statement_key_matches_truth'],
        description=(
            'Restore `_other` returning lo when the range is empty, which can equal the '
            "value it must differ from: 'Is (a × b) × 2 the same as a × (b × 2)?' keyed "
            'False at a small max_product.'
        ),
        edits={
            'backend/app/practice_gen/dna/na/multiplication.py': (
                '                return value + 1 if value == lo else lo\n',
                '                return lo  # planted mutation\n',
            )
        },
        command=["pytest", 'tests/unit/test_hint_contract.py::test_a_property_statement_keyed_false_is_false', "-q"],
        expected_check='§0 hint contract (property_statement_key_matches_truth)',
        expect_output_contains=['test_a_property_statement_keyed_false_is_false', "failed", *['keyed False']],
        baseline_must_not_contain=['test_a_property_statement_keyed_false_is_false && failed'],
    ),
    Mutation(
        name="review_overall_accepted_unchecked",
        asserts=["review_overall_matches_findings"],
        description=(
            "Let file_reviews accept any valid `overall` again, whatever the reply's own "
            "verdicts say -- how mat_g2_mg_q2_2 was filed PASS beside a CONCERN finding, "
            "inflating the PASS count in legacy_review_queue.json's census."
        ),
        edits={
            "tests/file_reviews.py": (
                '    if verdict_block["overall"] != derived:\n',
                '    if False:  # planted mutation\n',
            )
        },
        command=["pytest", "tests/unit/test_file_reviews.py::test_file_one_rejects_an_overall_its_findings_contradict", "-q"],
        expected_check="§5 filing (review_overall_matches_findings)",
        expect_output_contains=["test_file_one_rejects_an_overall_its_findings_contradict", "failed"],
        baseline_must_not_contain=["test_file_one_rejects_an_overall_its_findings_contradict && failed"],
    ),
    Mutation(
        name="review_response_copy_overwritten",
        asserts=["review_response_copy_not_overwritten"],
        description=(
            "Let file_reviews overwrite an existing .responses copy with a different reply "
            "again -- how 76 Phase B/C records, filed one node per call under a wave-level "
            "dispatch prefix, lost the raw response their digest binds."
        ),
        edits={
            "tests/file_reviews.py": (
                '        if stored.exists() and stored.read_bytes() != Path(source).read_bytes():\n',
                '        if False:  # planted mutation\n',
            )
        },
        command=["pytest", "tests/unit/test_file_reviews.py::test_file_one_refuses_to_overwrite_another_replys_raw_response", "-q"],
        expected_check="§5 filing (review_response_copy_not_overwritten)",
        expect_output_contains=["test_file_one_refuses_to_overwrite_another_replys_raw_response", "failed"],
        baseline_must_not_contain=["test_file_one_refuses_to_overwrite_another_replys_raw_response && failed"],
    ),
    Mutation(
        name="renderer_case_id_omits_node_id",
        asserts=["renderer_invocation_isolation"],
        description=(
            "Revert case_id to `packet-{index}-seed-{seed}`, the form that OMITS node_id. "
            "This is the SILENT half of the renderer concurrency defect: two different "
            "nodes then mint the same id, so when two of the six call sites collide their "
            "id SETS can coincide while the rendered structure belongs to the other "
            "process. The existing `set(active) != set(by_id)` guard passes, and one run "
            "attaches the other run's visual evidence with no crash and no warning. "
            "Measured cost before the fix: §6F reported 55 findings under concurrent load "
            "on a tree that had 61, against 61 on three clean runs. (A §5 figure was also "
            "cited originally and was misattributed -- see the module docstring.) "
            "Deliberately NOT aimed at the "
            "loud RuntimeError -- a plant that only trips that guard proves nothing new."
        ),
        edits={
            "tests/frontend_renderer.py": (
                '            case_id = f"{node_id}-packet-{index}-seed-{sample.get(\'seed\')}"\n',
                '            case_id = f"packet-{index}-seed-{sample.get(\'seed\')}"  # planted mutation\n',
            )
        },
        command=[
            "pytest",
            "tests/unit/test_frontend_renderer_isolation.py"
            "::test_two_nodes_at_the_same_index_and_seed_do_not_share_a_case_id",
            "-q",
        ],
        expected_check="§0 (two nodes at one index and seed may not share a case_id)",
        expect_output_contains=[
            "test_two_nodes_at_the_same_index_and_seed_do_not_share_a_case_id",
            "failed",
        ],
        baseline_must_not_contain=[
            "test_two_nodes_at_the_same_index_and_seed_do_not_share_a_case_id && failed"
        ],
    ),
    Mutation(
        name="renderer_shares_one_fixed_render_path",
        asserts=["renderer_invocation_isolation"],
        description=(
            "Revert the per-invocation `run-<pid>-<uuid4>` directory to the single fixed "
            "corpus/result pair every invocation used to share. This is the LOUD half: "
            "two concurrent runs overwrite each other's files. It carries its own "
            "mutation because the two halves MASK each other -- unique directories make "
            "the end-to-end behaviour correct even with the colliding id space restored, "
            "so a single end-to-end assertion would let the silent half survive."
        ),
        edits={
            "tests/frontend_renderer.py": (
                '        run_dir = SCRATCH / f"run-{os.getpid()}-{uuid.uuid4().hex}"\n'
                '        run_dir.mkdir(parents=True, exist_ok=False)\n',
                '        run_dir = SCRATCH  # planted mutation: one shared path again\n'
                '        run_dir.mkdir(parents=True, exist_ok=True)\n',
            )
        },
        command=[
            "pytest",
            "tests/unit/test_frontend_renderer_isolation.py"
            "::test_each_invocation_renders_in_its_own_directory",
            "-q",
        ],
        expected_check="§0 (each renderer invocation writes its own corpus and result)",
        expect_output_contains=[
            "test_each_invocation_renders_in_its_own_directory",
            "failed",
        ],
        baseline_must_not_contain=[
            "test_each_invocation_renders_in_its_own_directory && failed"
        ],
    ),
    Mutation(
        name="mutation_marker_shared_fixed_path",
        asserts=["mutation_marker_invocation_isolation"],
        description=(
            "Revert the per-invocation `MUTATION_IN_FLIGHT-<pid>-<uuid4>.json` kill-safety "
            "marker to the single fixed path every invocation used to share. On 2026-09-23 "
            "two concurrent corpus runs did exactly this: one run's normal exit deleted the "
            "other's marker, the other was then killed, and its plant survived with no "
            "record -- four plants escaped, two reached commits. Aimed at the CONCURRENT "
            "path, driven by a real second process: a plant that only trips single-run "
            "recovery proves nothing the pre-fix tests did not."
        ),
        edits={
            "tests/mutation_harness.py": (
                '    return _MARKER_DIR / f"MUTATION_IN_FLIGHT-{os.getpid()}-{uuid.uuid4().hex}.json"\n',
                '    return _MARKER_DIR / "MUTATION_IN_FLIGHT.json"  # planted mutation: one shared marker\n',
            )
        },
        command=[
            "pytest",
            "tests/unit/test_mutation_killsafe.py"
            "::test_a_concurrent_runs_normal_exit_leaves_the_killed_runs_plant_recoverable",
            "-q",
        ],
        expected_check="§0 (a concurrent run's normal exit may not delete another run's marker)",
        expect_output_contains=[
            "test_a_concurrent_runs_normal_exit_leaves_the_killed_runs_plant_recoverable",
            "failed",
        ],
        baseline_must_not_contain=[
            "test_a_concurrent_runs_normal_exit_leaves_the_killed_runs_plant_recoverable && failed"
        ],
    ),
    Mutation(
        name="mutation_recovery_reverts_live_plant",
        asserts=["mutation_marker_invocation_isolation"],
        description=(
            "Drop the liveness test from startup recovery, so a marker whose pid is still "
            "running is replayed like an orphan. That reverts another run's plant "
            "underneath it; the other run then scores its mutation against unmutated "
            "source and files a spurious SURVIVED -- a hole in the harness that does not "
            "exist, which is how the 2026-09-23 corpus became a false green."
        ),
        edits={
            "tests/mutation_harness.py": (
                "        if pid is not None and _pid_is_live(pid):\n",
                "        if False:  # planted mutation: live markers replayed as orphans\n",
            )
        },
        command=[
            "pytest",
            "tests/unit/test_mutation_killsafe.py"
            "::test_recovery_never_reverts_a_live_runs_plant",
            "-q",
        ],
        expected_check="§0 (startup recovery never reverts a live run's plant)",
        expect_output_contains=[
            "test_recovery_never_reverts_a_live_runs_plant",
            "failed",
        ],
        baseline_must_not_contain=[
            "test_recovery_never_reverts_a_live_runs_plant && failed"
        ],
    ),
    Mutation(
        name="mutation_run_starts_beside_live_run",
        asserts=["mutation_marker_invocation_isolation"],
        description=(
            "Keep the live marker untouched but let the new run carry on anyway. Its "
            "measurements then sit beside another run's live plant: a mutation it scores "
            "may run against source the other run has planted, the contention that "
            "produced nineteen INVALIDs and the spurious SURVIVED records."
        ),
        edits={
            "tests/mutation_harness.py": (
                "    if live:\n        raise SystemExit(\n",
                "    if False:  # planted mutation: start beside a live run\n        raise SystemExit(\n",
            )
        },
        command=[
            "pytest",
            "tests/unit/test_mutation_killsafe.py"
            "::test_recovery_refuses_to_start_beside_a_live_run",
            "-q",
        ],
        expected_check="§0 (a run refuses to start while another run has a live plant)",
        expect_output_contains=[
            "test_recovery_refuses_to_start_beside_a_live_run",
            "failed",
        ],
        baseline_must_not_contain=[
            "test_recovery_refuses_to_start_beside_a_live_run && failed"
        ],
    ),
    Mutation(
        name="restore_keeps_planted_bytecode",
        asserts=["mutation_restore_purges_bytecode"],
        description=(
            "Restore source text only, leaving __pycache__ alone -- the runner as it was "
            "until 2026-09-23. A planted command that exits in under a second puts the "
            "restore in the plant's own second; with a same-length plant the .pyc check "
            "(whole-second mtime + size) keeps the PLANT's bytecode live after the source "
            "is byte-identical. In that day's corpus `phase_ref_misassigned` (0.88s) did "
            "this to _manifest.py and seven §6 baselines went red until a later mutation "
            "rewrote the file. Neither `restored_clean` nor `input_digest` can see it."
        ),
        edits={
            "tests/mutation_harness.py": (
                "    if path.suffix == \".py\":\n"
                "        for pyc in (path.parent / \"__pycache__\").glob(f\"{path.stem}.*.pyc\"):\n",
                "    if False:  # planted mutation: planted bytecode outlives the restore\n"
                "        for pyc in (path.parent / \"__pycache__\").glob(f\"{path.stem}.*.pyc\"):\n",
            )
        },
        command=[
            "pytest",
            "tests/unit/test_mutation_killsafe.py"
            "::test_startup_recovery_leaves_no_planted_bytecode",
            "-q",
        ],
        expected_check="§0 (a restored plant leaves no bytecode compiled from it)",
        expect_output_contains=[
            "test_startup_recovery_leaves_no_planted_bytecode",
            "failed",
        ],
        baseline_must_not_contain=[
            "test_startup_recovery_leaves_no_planted_bytecode && failed"
        ],
    ),
    Mutation(
        name="restore_bypasses_bytecode_purge",
        asserts=["mutation_restore_purges_bytecode"],
        description=(
            "Write the original text straight back in `_restore`, the path every normal "
            "mutation takes, instead of going through `_write_back`. The purge rule then "
            "lives in the helper and is skipped one call site over -- the two-places "
            "defect shape. The helper's own mutation cannot catch this: the helper is "
            "intact, it is simply not called."
        ),
        edits={
            "tests/mutation_harness.py": (
                "        _write_back(path, text)\n        _IN_FLIGHT.pop(path, None)\n",
                "        path.write_text(text, encoding=\"utf-8\")  # planted mutation\n"
                "        _IN_FLIGHT.pop(path, None)\n",
            )
        },
        command=[
            "pytest",
            "tests/unit/test_mutation_killsafe.py"
            "::test_a_same_second_restore_leaves_no_planted_bytecode",
            "-q",
        ],
        expected_check="§0 (the normal restore path purges the plant's bytecode)",
        expect_output_contains=[
            "test_a_same_second_restore_leaves_no_planted_bytecode",
            "failed",
        ],
        baseline_must_not_contain=[
            "test_a_same_second_restore_leaves_no_planted_bytecode && failed"
        ],
    ),
    Mutation(
        name="apply_writes_before_validating_all_anchors",
        asserts=["mutation_apply_is_all_or_nothing"],
        description=(
            "Write each file of a multi-file plant during the anchor-validation pass, "
            "as `_apply` did until 2026-09-24. A plant whose SECOND anchor has moved "
            "then leaves the FIRST file planted in production source, and nothing can "
            "restore it: the exception escapes `_apply` before it returns `originals`, "
            "so the caller's `finally` has nothing to put back. This is the escape the "
            "`mutation_restore_purges_bytecode` row named as covered 'in practice only "
            "by the anchor preflight' -- a preflight being a second copy of the rule."
        ),
        edits={
            "tests/mutation_harness.py": (
                "        planned.append((path, text, text.replace(find, replace)))\n",
                '        path.write_text(text.replace(find, replace), encoding="utf-8")'
                "  # planted mutation\n"
                "        planned.append((path, text, text.replace(find, replace)))\n",
            )
        },
        command=[
            "pytest",
            "tests/unit/test_mutation_killsafe.py"
            "::test_a_later_moved_anchor_leaves_no_earlier_file_planted",
            "-q",
        ],
        expected_check="§0 (a multi-file plant is all-or-nothing)",
        expect_output_contains=[
            "test_a_later_moved_anchor_leaves_no_earlier_file_planted",
            "failed",
        ],
        baseline_must_not_contain=[
            "test_a_later_moved_anchor_leaves_no_earlier_file_planted && failed"
        ],
    ),
    Mutation(
        name="apply_plants_without_registering_in_flight",
        asserts=["mutation_apply_is_all_or_nothing"],
        description=(
            "Write a planted file without first registering it in `_IN_FLIGHT` and "
            "refreshing the kill-safety marker. The anchor preflight cannot predict "
            "ENOSPC, a read-only file, or a kill landing BETWEEN two writes, so a file "
            "already written must already be named by the marker. Distinct from "
            "`apply_writes_before_validating_all_anchors`: that one proves the "
            "all-anchors-first pass, this one proves the register-before-write pass. A "
            "two-site fix needs a mutation per site, or a surviving single-site plant "
            "proves nothing."
        ),
        edits={
            "tests/mutation_harness.py": (
                "        originals[path] = text\n        _IN_FLIGHT[path] = text\n"
                '        _write_marker()\n        path.write_text(mutated, encoding="utf-8")\n',
                "        originals[path] = text\n"
                '        path.write_text(mutated, encoding="utf-8")  # planted mutation\n',
            )
        },
        command=[
            "pytest",
            "tests/unit/test_mutation_killsafe.py"
            "::test_each_file_is_recoverable_before_its_write_lands",
            "-q",
        ],
        expected_check="§0 (a planted file is recoverable before its write lands)",
        expect_output_contains=[
            "test_each_file_is_recoverable_before_its_write_lands",
            "failed",
        ],
        baseline_must_not_contain=[
            "test_each_file_is_recoverable_before_its_write_lands && failed"
        ],
    ),
    Mutation(
        name="quote_tokeniser_merges_dash_joined_spans",
        asserts=["judgment_quote_provenance_5"],
        description=(
            "Drop the dashes from both sides of the quoted-span tokeniser, as it was "
            "until 2026-09-24. Two adjacent quoted values joined by a dash then merge "
            "into ONE span that no packet can contain, so the gate reports fabrication "
            "against a reviewer who quoted real text -- measured on mat_g1_na_q2_1, "
            "whose four accused spans each had halves appearing dozens of times in its "
            "own packet. Distinct from `fabricated_quote`, which proves the gate CATCHES "
            "a real fabrication; this proves it does not INVENT one."
        ),
        edits={
            "backend/app/practice_gen/validation/validate_judgment.py": (
'    r"""(?:(?<=^)|(?<=[\\s(\\[\\-–—]))([\'"])(.+?)\\1(?=[\\s.,;:)\\]\\-–—]|$)"""\n',
'    r"""(?:(?<=^)|(?<=[\\s(\\[]))([\'"])(.+?)\\1(?=[\\s.,;:)\\]]|$)"""  # planted mutation\n',
            )
        },
        command=[
            "pytest",
            "tests/unit/test_judgment_antitemplate.py"
            "::test_dash_joined_quotes_are_tokenised_separately",
            "-q",
        ],
        expected_check="§5 quote provenance (the tokeniser splits dash-joined spans)",
        expect_output_contains=[
            "test_dash_joined_quotes_are_tokenised_separately",
            "failed",
        ],
        baseline_must_not_contain=[
            "test_dash_joined_quotes_are_tokenised_separately && failed"
        ],
    ),
    Mutation(
        name="judgment_accepts_corrupt_rendered_visual",
        asserts=["judgment_visual_evidence_5"],
        description=(
            "Disable the freshness comparison for recorded render-derived visual "
            "evidence. A review can then retain a PASS after the actual drawn structure "
            "or its renderer-input digest changes."
        ),
        edits={
            "backend/app/practice_gen/validation/validate_judgment.py": (
                "        if reviewed_visual is not None and reviewed_visual != current_visual:\n",
                "        if False and reviewed_visual is not None and reviewed_visual != current_visual:\n",
            ),
        },
        command=["pytest", "tests/unit/test_judgment_visual_evidence.py", "-q"],
        expected_check="§5 (corrupt render-derived visual evidence makes a review stale)",
        expect_output_contains=["test_corrupt_rendered_visual_is_stale", "failed"],
        baseline_must_not_contain=["test_corrupt_rendered_visual_is_stale && failed"],
    ),
    Mutation(
        name="judgment_accepts_repaired_packet_claim",
        asserts=["judgment_packet_integrity_5"],
        description=(
            "Disable the binding between packet_digest and the exact samples recorded "
            "with the verdict. A dispatcher could then alter learner-visible evidence "
            "and retain the original delivered-packet claim."
        ),
        edits={
            "backend/app/practice_gen/validation/validate_judgment.py": (
                '    if recorded_digest != _json_digest(_packet_core_from_review(data)):\n',
                '    if False and recorded_digest != _json_digest(_packet_core_from_review(data)):\n',
            ),
        },
        command=["pytest", "tests/unit/test_judgment_merged_schema.py::test_packet_digest_cannot_be_repaired_to_modified_samples_by_claim", "-q"],
        expected_check="§5 (packet digest binds exact delivered learner-visible evidence)",
        expect_output_contains=["test_packet_digest_cannot_be_repaired", "failed"],
        baseline_must_not_contain=["test_packet_digest_cannot_be_repaired && failed"],
    ),
    Mutation(
        name="judgment_accepts_incomplete_requirement_snapshot",
        asserts=["judgment_clause_coverage_5"],
        description=(
            "Disable exact comparison of the packet's requirement decomposition with "
            "live MATATAG ground truth. Omitted, duplicated, altered, or invented clauses "
            "could otherwise inherit a perfect review."
        ),
        edits={
            "backend/app/practice_gen/validation/validate_judgment.py": (
                '    if data.get("requirements_snapshot") != expected_requirements:\n',
                '    if False and data.get("requirements_snapshot") != expected_requirements:\n',
            ),
        },
        command=["pytest", "tests/unit/test_judgment_merged_schema.py::test_requirement_omission_is_unadjudicable", "-q"],
        expected_check="§5 (requirement decomposition exactly matches live competency ground truth)",
        expect_output_contains=["test_requirement_omission_is_unadjudicable", "failed"],
        baseline_must_not_contain=["test_requirement_omission_is_unadjudicable && failed"],
    ),
    Mutation(
        name="judgment_accepts_unassessed_sample",
        asserts=["judgment_sample_assessments_5"],
        description=(
            "Disable exact per-sample assessment coverage. A delivered sample with an "
            "impossible context or ambiguous learner interaction could then be omitted "
            "from the response while the node remains PASS."
        ),
        edits={
            "backend/app/practice_gen/validation/validate_judgment.py": (
                '    if assessed_ids != sample_ids or len(assessed_ids) != len(set(assessed_ids)):\n',
                '    if False and (assessed_ids != sample_ids or len(assessed_ids) != len(set(assessed_ids))):\n',
            ),
        },
        command=["pytest", "tests/unit/test_judgment_merged_schema.py::test_missing_sample_assessment_is_rejected", "-q"],
        expected_check="§5 (every delivered sample receives explicit learner-facing assessments)",
        expect_output_contains=["test_missing_sample_assessment_is_rejected", "failed"],
        baseline_must_not_contain=["test_missing_sample_assessment_is_rejected && failed"],
    ),
    Mutation(
        name="judgment_filer_drops_reviewer_sample_assessments",
        asserts=["judgment_sample_assessments_5"],
        description=(
            "Plant the original lossless-filing defect: discard the blind reviewer's "
            "per-sample judgments while retaining the dispatch-time sample evidence."
        ),
        edits={
            "tests/file_reviews.py": (
                '    review["sample_assessments"] = assessments\n',
                '    review["sample_assessments"] = []\n',
            ),
        },
        command=["pytest", "tests/unit/test_file_reviews.py::test_file_one_preserves_complete_v2_judgment_and_dispatch_bytes", "-q"],
        expected_check="§5 filing path (blind per-sample judgments survive mechanical filing)",
        expect_output_contains=["test_file_one_preserves_complete_v2_judgment_and_dispatch_bytes", "failed"],
        baseline_must_not_contain=["test_file_one_preserves_complete_v2_judgment_and_dispatch_bytes && failed"],
    ),
    Mutation(
        name="judgment_filer_drops_reviewer_clause_evidence",
        asserts=["judgment_clause_coverage_5"],
        description=(
            "Plant the original lossless-filing defect for requirement judgments: discard "
            "the blind reviewer's exact clause evidence during the mechanical join."
        ),
        edits={
            "tests/file_reviews.py": (
                '    review["clause_evidence"] = clauses\n',
                '    review["clause_evidence"] = []\n',
            ),
        },
        command=["pytest", "tests/unit/test_file_reviews.py::test_file_one_preserves_complete_v2_judgment_and_dispatch_bytes", "-q"],
        expected_check="§5 filing path (blind clause judgments survive mechanical filing)",
        expect_output_contains=["test_file_one_preserves_complete_v2_judgment_and_dispatch_bytes", "failed"],
        baseline_must_not_contain=["test_file_one_preserves_complete_v2_judgment_and_dispatch_bytes && failed"],
    ),
    Mutation(
        name="judgment_accepts_foreign_dispatch_reviewer",
        asserts=["judgment_dispatch_provenance_5"],
        description="Remove the binding between each assessment reviewer and its dispatch identity (seed=42).",
        edits={
            "backend/app/practice_gen/validation/validate_judgment.py": (
                '        if dispatch is not None and entry.get("reviewer_identity") != dispatch.get("reviewer_identity"):\n',
                '        if False and dispatch is not None and entry.get("reviewer_identity") != dispatch.get("reviewer_identity"):\n',
            ),
        },
        command=["pytest", "tests/unit/test_judgment_merged_schema.py::test_assessment_identity_must_match_dispatch", "-q"],
        expected_check="§5 (assessment identity agrees with dispatch)",
        expect_output_contains=["test_assessment_identity_must_match_dispatch", "failed"],
        baseline_must_not_contain=["test_assessment_identity_must_match_dispatch && failed"],
    ),
    Mutation(
        name="judgment_accepts_mismatched_dispatch_clauses",
        asserts=["judgment_dispatch_provenance_5"],
        description="Remove exact dispatch-to-clause allocation enforcement (seed=42).",
        edits={
            "backend/app/practice_gen/validation/validate_judgment.py": (
                '        if not isinstance(assigned, list) or collections.Counter(map(str, assigned)) != collections.Counter(map(str, observed)):\n',
                '        if False:\n',
            ),
        },
        command=["pytest", "tests/unit/test_judgment_merged_schema.py::test_clause_must_belong_to_attributed_dispatch", "-q"],
        expected_check="§5 (exact dispatch clause allocation)",
        expect_output_contains=["test_clause_must_belong_to_attributed_dispatch", "failed"],
        baseline_must_not_contain=["test_clause_must_belong_to_attributed_dispatch && failed"],
    ),
    Mutation(
        name="judgment_accepts_changed_raw_response",
        asserts=["judgment_dispatch_provenance_5"],
        description=(
            "Disable the raw-response digest comparison. Identity and blindness fields "
            "would then be self-declared metadata detached from the exact returned review."
        ),
        edits={
            "backend/app/practice_gen/validation/validate_judgment.py": (
                '                elif hashlib.sha256(response_path.read_bytes()).hexdigest() != response_digest:\n',
                '                elif False and hashlib.sha256(response_path.read_bytes()).hexdigest() != response_digest:\n',
            ),
        },
        command=["pytest", "tests/unit/test_judgment_merged_schema.py::test_raw_response_drift_is_rejected", "-q"],
        expected_check="§5 (dispatch provenance binds the exact raw returned response)",
        expect_output_contains=["test_raw_response_drift_is_rejected", "failed"],
        baseline_must_not_contain=["test_raw_response_drift_is_rejected && failed"],
    ),
    Mutation(
        name="attestation_accepts_corrupt_rendered_visual",
        asserts=["capability_attestation_visual_evidence_6F"],
        description=(
            "Disable capability-attestation comparison of render-derived visual "
            "evidence. A medium clause could then retain PROVIDED after the learner's "
            "actual drawn structure changed."
        ),
        edits={
            "backend/app/practice_gen/validation/validate_capability.py": (
                '            if recorded_visual is not None and recorded_visual != current_visual:\n',
                '            if False and recorded_visual is not None and recorded_visual != current_visual:\n',
            ),
        },
        command=["pytest", "tests/unit/test_attestation_freshness.py::test_a_changed_rendered_visual_makes_attestation_stale", "-q"],
        expected_check="§6F (capability evidence expires when rendered visual structure changes)",
        expect_output_contains=["test_a_changed_rendered_visual", "failed"],
        baseline_must_not_contain=["test_a_changed_rendered_visual && failed"],
    ),
    Mutation(
        name="grader_rejects_correct_answer",
        asserts=['grading_contract_10'],
        description=(
            "Make the Lab v1 grader reject every submission. This is the worst defect "
            "class the system can have -- a pupil does the mathematics right and is told "
            "they are wrong -- and it had no gate until §10. The auditor written for it "
            "(Bug #002 fraction_shade portal=False vs v1/v2=True, #003 cloze, #004 mcq "
            "leniency) was referenced by zero gates. The live baseline is 5 real "
            "mis-gradings: list/ordering answers that lab_v2 accepts and portal+lab_v1 "
            "both reject, plus one time answer."
        ),
        edits={
            "backend/app/routes/matatag_router.py": (
                "    return {\n"
                '        "is_correct": is_correct,\n'
                '        "correct_answer": correct_answer_str,\n'
                '        "trap_triggered": trap_triggered,\n',
                "    return {\n"
                '        "is_correct": False,  # planted mutation: reject every answer\n'
                '        "correct_answer": correct_answer_str,\n'
                '        "trap_triggered": trap_triggered,\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_grade",
                 "--node-ids", "mat_g1_na_q1_0"],
        expected_check="§10 (a known-correct answer must be graded correct by all three graders)",
        expect_output_contains=["FAIL grading_contract", "told they are wrong"],
        baseline_must_not_contain=["FAIL grading_contract"],
    ),
    Mutation(
        name="predictable_option_placement",
        asserts=['option_placement'],
        description=(
            "Revert the option shuffle to the shared per-problem rng stream. Every "
            "formatter still calls shuffle, and each node's own ordering still looks "
            "random -- but the stream is at the same state on every node, so one seed "
            "puts the correct option in the same slot tree-wide. Measured before the fix: "
            "slot 1 on 93% of nodes at seed 11, slot 3 on 86% at seed 64. A pupil scores "
            "~90% on a practice set by always picking that position. No per-node check "
            "can see this; it is only visible across nodes."
        ),
        edits={
            "backend/app/practice_gen/formatters/_option_order.py": (
                '    option_rng(node_id, seed, salt).shuffle(items)\n',
                '    random.Random(seed).shuffle(items)  # planted mutation: shared stream\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_compat", "--only", "placement"],
        expected_check="§2E (the correct option's position must not be predictable from the seed)",
        expect_output_contains=["FAIL option_placement", "without doing any mathematics"],
        baseline_must_not_contain=["FAIL option_placement"],
    ),
    Mutation(
        name="formatter_unreachable_on_student_path",
        asserts=['formatters_reachable'],
        description=(
            "Stop the orchestrator recording which formatter it chose. §2C then cannot "
            "tell a served formatter from an unserved one and every advertised formatter "
            "reads as unreachable. This pins the field the check depends on: `format` "
            "holds the ROUTE name (read_mcq), which several formatters share, so "
            "reachability is unanswerable without `formatter_name` -- a first attempt at "
            "inferring it by fingerprinting mis-reported 62 unreachable pairs where the "
            "real number was 12."
        ),
        edits={
            "backend/app/services/orchestrator.py": (
                "            problem.formatter_name = formatter\n",
                "            problem.formatter_name = None  # planted mutation\n",
            )
        },
        # SCOPED 2026-10-17 (owner ruling 53): formatters_reachable has no floor now, so the six
        # standing pairs make the unscoped baseline red. Proven on an lc whose baseline is clean
        # and which the plant reaches (Mandate 5).
        command=["backend.app.practice_gen.validation.validate_compat", "--only", "reachable",
                 "--node-ids", "mat_g1_na_q1_0"],
        expected_check="§2C (an advertised formatter must be reachable by the student path)",
        expect_output_contains=["FAIL formatters_reachable"],
        baseline_must_not_contain=["FAIL formatters_reachable"],
    ),
    Mutation(
        name="medium_composition_skipped_at_selection",
        asserts=["medium_composition"],
        description=(
            "Ruling 15 (owner, 2026-10-02): a node whose competency names a medium the "
            "learner works in serves it on >= 50% of items, by composing its formatter SET. "
            "Skip the composition at the orchestrator's selection site -- the one the "
            "student path uses -- and the dropped text formatters are served again while "
            "the advertised list (registry) still omits them. §2J must name a composed "
            "node serving a formatter ruling 15 removed."
        ),
        edits={
            "backend/app/services/orchestrator.py": (
                "            available = compose_for_node(node_id, available)\n",
                "            available = list(available)  # planted mutation\n",
            )
        },
        command=["backend.app.practice_gen.validation.validate_compat", "--only", "medium"],
        expected_check="§2J (a medium-naming competency is served in that medium on >= 50% of items)",
        expect_output_contains=["FAIL medium_composition", "which ruling 15 composed away"],
        baseline_must_not_contain=["FAIL medium_composition"],
    ),
    Mutation(
        name="medium_clause_left_unclassified",
        asserts=["medium_composition"],
        description=(
            "Every knowledge-graph clause naming a medium must be classified COMPOSED, "
            "DEBT or EXEMPT, so a new grade's 'illustrate' or 'draw' clause cannot pass by "
            "not being listed (memory: allowlist checks drift silently). Re-key one DEBT "
            "entry so the live clause is unclassified and the entry names nothing; §2J must "
            "report both directions by name."
        ),
        edits={
            "backend/app/practice_gen/medium_composition.py": (
                "        'drawing_the_line_of_symmetry': {",
                "        'drawing_the_line_of_symmetry_planted': {",
            )
        },
        command=["backend.app.practice_gen.validation.validate_compat", "--only", "medium"],
        expected_check="§2J (every medium clause classified; no stale entry)",
        expect_output_contains=["FAIL medium_composition", "classified in nothing",
                                "names no live medium clause"],
        baseline_must_not_contain=["FAIL medium_composition"],
    ),
    Mutation(
        name="medium_composition_skipped_in_advertised_set",
        asserts=["formatters_reachable"],
        description=(
            "The other half of ruling 15's one rule: what a node ADVERTISES (and the Lab "
            "offers). Skip the composition in get_node_formatters and every composed node "
            "advertises text formatters the student path can no longer select. That is "
            "§2C's defect class exactly -- a menu wider than what is served."
        ),
        edits={
            "backend/app/practice_gen/registry.py": (
                "    return compose_for_node(node_id, result)\n",
                "    return result  # planted mutation\n",
            )
        },
        # SCOPED 2026-10-17 (owner ruling 53): formatters_reachable has no floor now, so the six
        # standing pairs make the unscoped baseline red. Proven on an lc whose baseline is clean
        # and which the plant reaches (Mandate 5).
        command=["backend.app.practice_gen.validation.validate_compat", "--only", "reachable",
                 "--node-ids", "mat_g1_na_q1_9"],  # measured: the plant reaches 12 clean lcs
        expected_check="§2C (an advertised formatter must be reachable by the student path)",
        expect_output_contains=["FAIL formatters_reachable"],
        baseline_must_not_contain=["FAIL formatters_reachable"],
    ),
    Mutation(
        name="batch_pins_formatter_before_context",
        asserts=["batch_matches_single"],
        description=(
            "Reintroduce the portal batch feed's defect: pin a formatter per item before "
            "the item's context exists. Until 2026-10-02 generate_batch did exactly this, "
            "and 439 of 755 batches raised (HTTP 500 on /practice/{id}/batch) while every "
            "check sampled only the single path. §2K must see the feed serving something "
            "the student path does not."
        ),
        edits={
            "backend/app/services/orchestrator.py": (
                "                seed=base_seed + i,\n",
                "                seed=base_seed + i,\n                formatter=['mcq', 'cloze'][i % 2],  # planted mutation\n",
            )
        },
        command=["backend.app.practice_gen.validation.validate_compat", "--only", "batch"],
        expected_check="§2K (the portal batch feed serves what the student path serves)",
        expect_output_contains=["FAIL batch_matches_single"],
        baseline_must_not_contain=["FAIL batch_matches_single"],
    ),
    Mutation(
        name="hint_names_regrouping_before_it_is_taught",
        asserts=["vocabulary_gating"],
        description=(
            "Owner ruling 17: no hint names the regrouping algorithm until the node's "
            "vocabulary includes regrouping. Restore the subtraction DNA's old fallback, "
            "'borrow', so a Grade 1 node is again told 'so we need to borrow' on 10 - 2. "
            "The graph lists the forbidden term as 'regrouping', so this proves §1D reads "
            "NOT_YET_KNOWN_FORMS (the whole-term match passed this exact defect on 16 nodes "
            "with §1D green, 2026-10-03)."
        ),
        edits={
            "backend/app/practice_gen/dna/na/subtraction.py": (
                'VOCAB_REGROUP      = VocabGated(requires_vocab="regrouping", preferred="regroup",       fallback="")',
                'VOCAB_REGROUP      = VocabGated(requires_vocab="regrouping", preferred="regroup",       fallback="borrow")  # planted mutation',
            )
        },
        command=["backend.app.practice_gen.validation.validate_matrix", "--node", "mat_g1_na_q3_0"],
        expected_check="§1D (vocabulary gating, including the forms of a NOT_YET_KNOWN term)",
        expect_output_contains=["NOT_YET_KNOWN", "regrouping"],
        baseline_must_not_contain=["NOT_YET_KNOWN"],
    ),
    Mutation(
        name="dangling_node_reference",
        asserts=['node_references_resolve'],
        description=(
            "Add a node id that does not exist to a served code path. placement.py already "
            "carries 7 such ids (its forward-looking G4-G10 ladder), latent because nothing "
            "calls it -- but nothing asserted that a referenced node RESOLVES, so a live one "
            "would raise 'No DNA mappings found' in front of a student. This is the Scaling "
            "Mandate in miniature: fine while G1-3 are the only grades, silently wrong after."
        ),
        edits={
            "backend/app/services/curriculum.py": (
                "from backend.app import models\n",
                'from backend.app import models\n'
                '_PLANTED_NODE = "mat_g9_na_q1_7"  # planted mutation: absent from the registry\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_compat", "--only", "references"],
        expected_check="§2F (every node id referenced in the app must exist in the registry)",
        expect_output_contains=["FAIL node_references_resolve", "mat_g9_na_q1_7"],
        baseline_must_not_contain=["FAIL node_references_resolve"],
    ),
    Mutation(
        name="malformed_competency_bound",
        asserts=['all_competency_bounds_parse'],
        description=(
            "Make the bounds parser return an inverted (min, max) range. The ~20-row "
            "fixture table above still passes -- its hand-written G1-3 cases do not cover "
            "the mutated path -- which is exactly why the tree-wide property exists. A "
            "fixture proves specific readings; only the property catches a parser that "
            "starts returning nonsense on nodes nobody wrote a case for."
        ),
        edits={},
        apply_fn=lambda: _plant_inverted_bound(),
        command=["backend.app.practice_gen.validation.validate_compat", "--only", "bounds_property"],
        expected_check="§2G (every node's competency bounds parse to a well-formed shape)",
        expect_output_contains=["FAIL all_competency_bounds_parse", "min > max"],
        baseline_must_not_contain=["FAIL all_competency_bounds_parse"],
    ),
    Mutation(
        name="strict_competency_bound_becomes_inclusive",
        asserts=["competency_bounds_parsing"],
        description=(
            "Treat 'less than N' as inclusive N. The tree-wide shape property still sees "
            "a valid ordered tuple, but the exact curriculum-reading fixture must reject "
            "the off-by-one that previously served 20 or 100 on strict-bound nodes."
        ),
        edits={
            "backend/app/practice_gen/registry.py": (
                "                if match.group(1) == \"less than\":\n"
                "                    ceiling -= 1\n",
                "                if match.group(1) == \"less than\":\n"
                "                    ceiling += 0  # planted mutation: strict bound is inclusive\n",
            )
        },
        command=["backend.app.practice_gen.validation.validate_compat", "--only", "bounds_fixture"],
        expected_check="§2G exact fixture (strict curriculum bounds stay exclusive)",
        expect_output_contains=["FAIL competency_bounds_parsing", "expected key 'max_minuend'"],
        baseline_must_not_contain=["FAIL competency_bounds_parsing"],
    ),
    Mutation(
        name="competency_scope_narrowed",
        asserts=["competency_scope_not_narrowed"],
        description=(
            "Blind the parser to two-sided phrasing: `_regrouping_is_two_sided` always "
            "returns False, so \"with and without regrouping\" is read as the one-sided "
            "\"without regrouping\" it contains as a substring. That is the historical "
            "defect's semantics -- mat_g3_na_q2_1 and mat_g2_na_q1_9 bind regrouping to a "
            "single case and render 0/120 carries. Every other stage stays green, because "
            "narrowing a bound REMOVES items and nothing downstream has anything to "
            "complain about. This is the shape a whole grade can inherit in silence.\n"
            "Planted at the predicate, not at either call site, deliberately: the fix put "
            "a guard at BOTH sites, so reverting one leaves the other still correct and "
            "the mutation survives while proving nothing. A mutation must land where the "
            "behaviour actually changes -- verified by watching it survive the call-site "
            "edit first."
        ),
        edits={
            "backend/app/practice_gen/registry.py": (
                "    return any(phrase in text for phrase in _TWO_SIDED_REGROUPING_PHRASES)",
                "    return False",
            ),
        },
        command=["backend.app.practice_gen.validation.validate_compat", "--only", "scope"],
        expected_check="§2H (a competency naming both cases must not be bound to one)",
        expect_output_contains=["FAIL competency_scope_not_narrowed", "mat_g3_na_q2_1"],
        baseline_must_not_contain=["FAIL competency_scope_not_narrowed"],
    ),
    Mutation(
        name="unproducible_variant_declared",
        asserts=["declared_variants_are_producible"],
        description=(
            "Drop the production curriculum-reach filter from the variant-coverage candidate builder, "
            "so nodes start declaring variant values their own competency excludes and the "
            "unproducible count climbs above its floor. This is the shape that hid for 31 "
            "nodes: the packet builder swallowed each failed render with `except Exception: "
            "return None`, so a declared-but-impossible variant simply vanished and the "
            "reviewer got a thinner packet with no indication anything was missing."
        ),
        # The bounds guards are redundant with _variant_reaches_this_node.  A plant that
        # removes only them does not alter candidates and therefore proves nothing.
        #
        # The original read "if bound is None or _bound_allows(bound, v):\n pairs.add(...)"
        # and matched ZERO times -- the loop had been restructured into guard-clause form
        # when the later filters were added, so this mutation raised "anchor matched 0
        # times" instead of testing anything and §2I's proof was stale (Mandate 2).
        #
        # Re-pointing it at the FIRST guard clause alone made it SURVIVE. The builder
        # filters against bounds TWICE -- once per-DNA (`bound`) and once against the
        # node's effective bounds (`eff`), which are the same values on a single-DNA node
        # -- so removing one changes nothing: candidates 964, findings 0. Removing both
        # takes candidates to 1633 and findings to 644. The redundancy is deliberate (a
        # multi-DNA node renders on one DNA while declaring for several), so the plant
        # must cover both sites: a mutation has to land where BEHAVIOUR changes, not
        # merely where the rule is written.
        edits={
            "backend/app/practice_gen/validation/judgment_packets.py": (
                "                    if not _variant_reaches_this_node(node_id, dna_name, var_name, v):\n"
                "                        continue\n",
                "                    if False:  # planted mutation: production reach gate dropped\n"
                "                        continue\n",
            ),
        },
        command=["backend.app.practice_gen.validation.validate_compat", "--only", "producible"],
        expected_check="§2I (a declared discrete variant must be producible)",
        expect_output_contains=["FAIL declared_variants_are_producible"],
        baseline_must_not_contain=["FAIL declared_variants_are_producible"],
    ),
    Mutation(
        name="coverage_map_gap",
        asserts=["assertion_coverage_8"],
        description=(
            "Declare an assertion with no mutation and no allowlist entry (originally: remove "
            "one from the allowlist without writing its mutation). §8 must then report it as "
            "neither proven nor excused. This is the gate that stops the "
            "deficit growing: before §8, `Mutation.expected_check` was free text and "
            "nothing could state which assertions were proven, so '17 of 24 checks' "
            "counted a REF as proven when one of its sub-assertions was -- while "
            "validate_matrix alone emits 26 assertion labels behind ~11 refs."
        ),
        edits={
            # RE-ANCHORED 2026-10-17 (P2-A). This planted by deleting an UNPROVEN_ASSERTIONS
            # entry (`worker_crash` until 2026-09-17, then `census_unit_tests`). H-02 paid
            # every entry it could, so an allowlist anchor keeps vanishing. The same §8
            # direction -- an assertion neither proven nor excused -- is planted instead by
            # declaring a NEW label no mutation names, in a module's ASSERTIONS.
            "backend/app/practice_gen/validation/validate_naming.py": (
                '    "content_finding_named",   # a content finding lacks lc/route, witness seed or substitute, or owed build\n',
                '    "content_finding_named",   # a content finding lacks lc/route, witness seed or substitute, or owed build\n'
                '    "planted_unproven_assertion",  # planted mutation: declared, no mutation written\n',
            )
        },
        command=["pytest", "tests/unit/test_coverage_selfcheck.py", "-q", "-p", "no:cacheprovider"],
        expected_check="§8 (every assertion is proven by a mutation or on a shrinking allowlist)",
        # The marker names the planted LABEL, and the baseline guard does too. It used to
        # be the bare rollup line "FAIL assertion_coverage", which stopped discriminating
        # the moment §8 could be red for any other reason -- and since 2026-09-12 it can
        # be: §8 now counts EXECUTED proofs, so during the very run that produces them it
        # reports every not-yet-proven label. That made this mutation score INVALID
        # against a baseline it had itself caused. The specific conjunction survives a red
        # baseline, which is what a mutation's guard has to do.
        expect_output_contains=["test_every_assertion_is_proven_or_excused"],
        baseline_must_not_contain=["test_every_assertion_is_proven_or_excused"],
    ),
    Mutation(
        name="source_edited_without_reproof",
        asserts=["mutation_proof_integrity_8"],
        description=(
            "Edit pipeline source and re-run §8 WITHOUT re-running the mutation table. Every "
            "proof record on disk was taken against different bytes, so none of them "
            "describes what now runs, and §8 must say so rather than inheriting the last "
            "run's green. This is the direction that makes execution-proof worth having: a "
            "proof that cannot go stale is a checkbox with a digest on it."
        ),
        # RE-AIMED 2026-09-17, from the SYMPTOM to the MECHANISM, and this one could not
        # simply be redirected like its seven siblings. The old plant added a comment to
        # `dna/base.py`, moving the input digest so every record on disk went stale. No
        # unit test can hold that still: `tree_moved` is true when ANY record is stale, so
        # during the ~70-minute table run the corpus is legitimately mixed and such a test
        # is red for a reason that is not the plant. That is trap 2's self-poisoning, and
        # routing it through a test module would have re-poisoned the baseline of all
        # seven other mutations in that file.
        #
        # So it now plants into the comparison that makes staleness detectable at all, and
        # the test builds a stale record by hand. NAMED LIMIT: this proves the digest
        # comparison in `verify_proof` is live, NOT the end-to-end claim that editing
        # pipeline source reds §8. That end-to-end direction remains unproven and is named
        # in the contract row.
        edits={
            "backend/app/practice_gen/validation/mutation_proof.py": (
                '    if record["input_digest"] != current_input_digest:\n',
                '    if False:  # planted mutation: a proof from another tree is accepted\n',
            )
        },
        command=["pytest", "tests/unit/test_coverage_selfcheck.py", "-q", "-p", "no:cacheprovider"],
        expected_check="§8 (an executed-mutation proof record that no longer describes the tree)",
        expect_output_contains=["test_a_proof_from_a_different_tree_is_rejected"],
        baseline_must_not_contain=["test_a_proof_from_a_different_tree_is_rejected"],
    ),
    # ---------------------------------------------------------------------------
    # §1J / §1K -- the two bounded lints on what a pupil READS, added 2026-09-12 while
    # both counts were zero (Scaling Mandate 5). Each plant reverts a real composition
    # site to the shape that was live before the fix, so the mutation is the defect the
    # gate was built on rather than an invented one.
    # ---------------------------------------------------------------------------
    Mutation(
        name="count_noun_disagrees",
        asserts=["count_noun_agreement_1J"],
        description=(
            "Interpolate a count and a plural noun with a bare f-string, the way "
            "'jump back 1 units' reached pupils. §1J must catch a stem whose noun "
            "disagrees with its own count -- including inside a quoted statement, which "
            "is where 'Taking away 1 cookies' was hiding."
        ),
        edits={
            # Re-anchored in H3-R1: the stem became a structured fill, so the same defect (the
            # noun printed plural whatever the count) is planted through its `units` slot.
            "backend/app/practice_gen/dna/na/subtraction.py": (
                '                 dict(a=A, b=JUMP, units=_noun_slot(b_val, "units", ["units"], "count_noun of \'units\'"))),\n',
                '                 dict(a=A, b=JUMP, units=S("units", E(("units",), "bare plural")))),  # planted mutation\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_language",
                 "--node-ids", "mat_g2_na_q2_3"],
        expected_check="§1J (an explicit count and its noun agree in the rendered text)",
        expect_output_contains=["mat_g2_na_q2_3 && 1 units"],
        baseline_must_not_contain=["count_noun_agreement_1J ("],
    ),
    Mutation(
        name="count_noun_singular_after_many",
        asserts=["count_noun_singular_after_many_1J"],
        description=(
            "Let the spine's inflection singularise a slot phrase after ANY count instead "
            "of after 1, so a themed stem reads '840 dog treat'. That is the shape served "
            "on mat_g3_na_q2_3 seed 500 ('828 cat toy and 6321 water bowl'), planted on a "
            "spine-served lc whose §1J baseline is clean. The mirror direction must catch "
            "it from the generator's own noun inventory, never from the next token alone."
        ),
        edits={
            # Re-anchored in H3-R2: the inflection moved from Spine.render into the shared
            # render_spine_text (one indent level less); the same defect is planted there.
            "backend/app/practice_gen/dna/base.py": (
                '                    rf"\\b(1)\\s+{re.escape(plural_str)}\\b",\n'
                '                    rf"1 {sing_str}",\n',
                '                    rf"\\b(\\d+)\\s+{re.escape(plural_str)}\\b",\n'
                '                    rf"\\g<1> {sing_str}",  # planted mutation: any count\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_language",
                 "--node-ids", "mat_g2_na_q2_7"],
        expected_check="§1J mirror (a count of two or more before a declared-singular count noun)",
        expect_output_contains=["FAIL count_noun_singular_after_many_1J (", "mat_g2_na_q2_7: seed"],
        baseline_must_not_contain=["FAIL count_noun_singular_after_many_1J"],
    ),
    Mutation(
        name="indefinite_article_ignores_next_word",
        asserts=["indefinite_article_1J"],
        description=(
            "Let the spine renderer write its template's literal 'A'/'a' whatever the slot "
            "after it, restoring the defect owner ruling 40 fixed: 'A art fair has 600 "
            "paintbrushes' (mat_g2_na_q2_7 seed 17, spine sub_removes). The plant is in the "
            "generator, not in the shared article rule, so §1J's check -- which asks that same "
            "rule about the rendered text -- must catch it by name."
        ),
        edits={
            "backend/app/practice_gen/dna/base.py": (
                "    result = _SPINE_ARTICLE.sub(_article, template).format(**values)\n",
                "    result = template.format(**values)  # planted mutation: article ignores the next word\n",
            )
        },
        command=["backend.app.practice_gen.validation.validate_language",
                 "--node-ids", "mat_g2_na_q2_7"],
        expected_check="§1J article (an indefinite article agrees with the sound of the next word)",
        expect_output_contains=["FAIL indefinite_article_1J (", "A art"],
        baseline_must_not_contain=["FAIL indefinite_article_1J"],
    ),
    Mutation(
        name="pupil_text_field_goes_unlinted",
        asserts=["unclassified_pupil_text_1J"],
        description=(
            "Drop `hints` from §1J's pupil-text classification, restoring the exact hole "
            "measured on 2026-09-21: the student path emits `hints`, a LIST, and the lint "
            "read `hint`, singular, so NO hint text had ever been checked while §1J stood "
            "at 0 findings over 9,060 samples. The reach direction must name the field "
            "rather than let a silent allowlist shrink back."
        ),
        edits={
            "backend/app/practice_gen/validation/validate_language.py": (
                '    "hints",            # the list the student path emits\n',
                '    # planted mutation: the field silently drops out of the classification\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_language",
                 "--node-ids", "mat_g2_na_q3_0"],
        expected_check="§1J reach (a string-bearing payload field is linted or excluded)",
        expect_output_contains=["FAIL unclassified_pupil_text_1J", "'hints'"],
        baseline_must_not_contain=["FAIL unclassified_pupil_text_1J"],
    ),
    Mutation(
        name="stem_points_at_an_undrawn_display",
        asserts=["dangling_visual_reference_1M"],
        description=(
            "Stop the competency's 'using models' clause binding `fraction_task_mode`, "
            "which sends mat_g1_na_q4_1 back to mcq/cloze. Its stem still reads 'Look at "
            "the fraction models for 1/2 and 1/4' while the item draws nothing -- the "
            "exact state measured on 11 of 20 seeds before 2026-09-21. §1M must catch a "
            "stem that points at a display the item never draws."
        ),
        edits={
            "backend/app/practice_gen/registry.py": (
                '        if "using models" in text or "using a model" in text or "using model" in text:\n',
                '        if False:  # planted mutation: the "using models" clause stops binding\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_reference",
                 "--node-ids", "mat_g1_na_q4_1"],
        expected_check="§1M (a stem that points at a display is served with one drawn)",
        expect_output_contains=["FAIL dangling_visual_reference_1M",
                                "mat_g1_na_q4_1 && points at a display"],
        baseline_must_not_contain=["FAIL dangling_visual_reference_1M"],
    ),
    Mutation(
        name="dna_ignores_a_declared_variant",
        asserts=["variant_not_exhibited_2L", "attester_packet_refused_2L"],
        description=(
            "Make the probability-experiment DNA ignore a REQUESTED experiment type and "
            "always run a coin toss -- the defect shape ruling 26 measured 545 times: the "
            "variant is still declared, §2I still renders it without raising, and no "
            "learner ever sees it. On mat_g3_dp_q3_0 every experiment type is recorded "
            "and rendered at baseline, and each is a provider variant of one of its own "
            "(non-enumeration) capabilities, so §2L must name both the substituted pair "
            "and the Attester packet the builder now refuses. Pinned to a constant, not "
            "to the seeded random choice: a random pick records the requested value at "
            "some seed by chance (2 of 64 attempts suffice for the builder), and the plant "
            "would prove nothing."
        ),
        edits={
            "backend/app/practice_gen/dna/dp/probability_experiment.py": (
                '    exp_type = profile.get("experiment_type") or rng.choice(["coin_toss", "die_roll", "spinner", "colored_tiles"])\n',
                '    exp_type = "coin_toss"  # planted mutation: a requested experiment type is ignored\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_exhibit",
                 "--node-ids", "mat_g3_dp_q3_0"],
        expected_check="§2L (a declared variant reaches the render; its Attester packet builds)",
        expect_output_contains=[
            "FAIL variant_not_exhibited_2L",
            "mat_g3_dp_q3_0 && experiment_type='die_roll' is not exhibited [class B]",
            "FAIL attester_packet_refused_2L",
            "mat_g3_dp_q3_0 && provider_variant_stratification_6F",
        ],
        baseline_must_not_contain=["FAIL variant_not_exhibited_2L",
                                   "FAIL attester_packet_refused_2L"],
    ),
    Mutation(
        name="refused_capability_goes_unnamed",
        asserts=["attester_packet_refused_2L"],
        description=(
            "Treat every packet refusal as node-wide, so a second capability refused for "
            "the SAME provider variant is folded into the first. That is the defect §2L "
            "shipped with for one chain on 2026-10-09: refusals were deduplicated by "
            "message text, and 7 of 41 refused capabilities (two sharing "
            "('context', 'word_problem'), etc.) went unnamed while the contract row said "
            "every refusing capability is named."
        ),
        edits={
            "backend/app/practice_gen/validation/validate_exhibit.py": (
                '            if refusal.node_wide:\n',
                '            if True:  # planted mutation: every refusal deduplicated as node-wide\n',
            )
        },
        command=["pytest", "tests/unit/test_validate_exhibit.py", "-q", "-p", "no:cacheprovider",
                 "-k", "refused"],
        expected_check="§2L packet fold-in (every refusing capability is named)",
        expect_output_contains=["test_two_capabilities_refused_for_one_variant_are_both_named"],
        baseline_must_not_contain=["test_two_capabilities_refused_for_one_variant_are_both_named"],
    ),
    Mutation(
        name="dna_ignores_an_unrecorded_variant",
        asserts=["variant_not_exhibited_2L"],
        description=(
            "Pin the bar-graph scale to 5 whatever was requested. mat_g3_dp_q3_1 records "
            "its scale as the integer it USES (10), never the declared label "
            "('scale_10'), so criterion (a) cannot match it at baseline: every scale "
            "value there is exhibited by criterion (b) alone, its render differing from "
            "each sibling's. This proves (b) does not over-accept -- with the scale "
            "ignored, all three render alike and must be named -- on a path where "
            "recorded evidence cannot rescue the pair."
        ),
        edits={
            "backend/app/practice_gen/dna/dp/bar_graphs.py": (
                '    scale = _SCALE_MAP.get(scale_level, 5)\n',
                '    scale = 5  # planted mutation: the requested scale is ignored\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_exhibit",
                 "--node-ids", "mat_g3_dp_q3_1"],
        expected_check="§2L criterion (b): an unrecorded variant must still change the render",
        expect_output_contains=[
            "FAIL variant_not_exhibited_2L",
            "mat_g3_dp_q3_1 && scale='scale_10' is not exhibited",
        ],
        baseline_must_not_contain=["FAIL variant_not_exhibited_2L"],
    ),
    Mutation(
        name="second_option_answers_too",
        asserts=["option_degeneracy_1K"],
        description=(
            "Make a distractor carry the keyed answer's exact value, so two of the four "
            "options are right and a pupil who picks the wrong right one is marked wrong. "
            "§1K must catch it by VALUE rather than by string equality."
        ),
        edits={
            # Plants in the PIPELINE, not in the check: an off-by-one in the pool slice
            # that lets the correct answer into the distractor list. The first plant tried
            # here -- emptying fmt_mcq's `seen` dedup set -- SURVIVED, because no
            # distractor pool on this tree happens to contain the key as a string, so the
            # plant never reached the code §1K runs on (Mandate 2, second cause). Recorded
            # rather than quietly replaced.
            "backend/app/practice_gen/formatters/textual/fmt_mcq.py": (
                "    distractors = candidates[:3]\n",
                "    distractors = [correct] + candidates[:2]\n",
            )
        },
        command=["backend.app.practice_gen.validation.validate_options",
                 "--node-ids", "mat_g1_na_q4_2"],
        expected_check="§1K (exactly one option may answer the question)",
        expect_output_contains=["option_degeneracy_1K", "carry the keyed answer's exact value"],
        baseline_must_not_contain=["option_degeneracy_1K ("],
    ),
    # ---------------------------------------------------------------------------
    # The MCQ answer-key family: five assertions guarding the options a pupil actually
    # chooses between. All five were on §8's unproven allowlist -- the largest cluster of
    # assertion debt in the harness, and the one closest to the student.
    # ---------------------------------------------------------------------------
    Mutation(
        name="mcq_wrong_option_count",
        asserts=["mcq_option_count"],
        description="Serve three options instead of four, so the pupil is choosing from a short menu.",
        edits={
            "backend/app/practice_gen/formatters/textual/fmt_mcq.py": (
                '    format_data = {\n        "options": options,\n        "correct_key": correct_key,\n        "context": context_variant,\n    }\n',
                '    options = options[:3]  # planted mutation: short option list\n' + '    format_data = {\n        "options": options,\n        "correct_key": correct_key,\n        "context": context_variant,\n    }\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_matrix", "--node", "mat_g1_na_q1_0"],
        expected_check="§4/§1C (MCQ option count)",
        expect_output_contains=["mcq_option_count"],
        baseline_must_not_contain=["mcq_option_count"],
    ),
    Mutation(
        name="mcq_no_correct_option",
        asserts=["mcq_correct_presence"],
        description=(
            "Mark every option incorrect. The pupil cannot answer correctly no matter what "
            "they choose, and nothing that reads the stem would notice."
        ),
        edits={
            "backend/app/practice_gen/formatters/textual/fmt_mcq.py": (
                '    format_data = {\n        "options": options,\n        "correct_key": correct_key,\n        "context": context_variant,\n    }\n',
                '    options = [dict(o, is_correct=False) for o in options]  # planted mutation\n' + '    format_data = {\n        "options": options,\n        "correct_key": correct_key,\n        "context": context_variant,\n    }\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_matrix", "--node", "mat_g1_na_q1_0"],
        expected_check="§4/§1C (an MCQ must contain its correct answer)",
        expect_output_contains=["mcq_correct_presence"],
        baseline_must_not_contain=["mcq_correct_presence"],
    ),
    Mutation(
        name="mcq_duplicate_options",
        asserts=["mcq_option_uniqueness"],
        description=(
            "Duplicate an option value, so two choices are indistinguishable and one of "
            "them is 'wrong' while reading identically to the right one."
        ),
        edits={
            "backend/app/practice_gen/formatters/textual/fmt_mcq.py": (
                '    format_data = {\n        "options": options,\n        "correct_key": correct_key,\n        "context": context_variant,\n    }\n',
                '    if len(options) > 1:  # planted mutation: duplicate a value\n'
                '        options[-1] = dict(options[-1], value=options[0]["value"])\n' + '    format_data = {\n        "options": options,\n        "correct_key": correct_key,\n        "context": context_variant,\n    }\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_matrix", "--node", "mat_g1_na_q1_0"],
        expected_check="§4/§1C (MCQ options must be distinct)",
        expect_output_contains=["mcq_option_uniqueness"],
        baseline_must_not_contain=["mcq_option_uniqueness"],
    ),
    Mutation(
        name="mcq_empty_option_value",
        asserts=["mcq_option_validity"],
        description=(
            "Blank one option's value. It renders as an empty choice the pupil can select "
            "and can never be right."
        ),
        edits={
            "backend/app/practice_gen/formatters/textual/fmt_mcq.py": (
                '    format_data = {\n        "options": options,\n        "correct_key": correct_key,\n        "context": context_variant,\n    }\n',
                '    if options:  # planted mutation: blank an option\n'
                '        options[-1] = dict(options[-1], value="")\n' + '    format_data = {\n        "options": options,\n        "correct_key": correct_key,\n        "context": context_variant,\n    }\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_matrix", "--node", "mat_g1_na_q1_0"],
        expected_check="§4/§1C (no MCQ option may be empty)",
        expect_output_contains=["mcq_option_validity"],
        baseline_must_not_contain=["mcq_option_validity"],
    ),
    Mutation(
        name="mcq_key_disagrees_with_option",
        asserts=["mcq_correct_value_mismatch"],
        description=(
            "Flag a DIFFERENT option as correct from the one the answer key names. The "
            "pupil who answers correctly is marked wrong -- the same class §10 catches at "
            "the grader, caught here at the payload instead."
        ),
        edits={
            "backend/app/practice_gen/formatters/textual/fmt_mcq.py": (
                '    format_data = {\n        "options": options,\n        "correct_key": correct_key,\n        "context": context_variant,\n    }\n',
                '    if len(options) > 1:  # planted mutation: key names a different option\n'
                '        options = [dict(o, is_correct=(i == (0 if not o["is_correct"] else 1)))\n'
                '                   for i, o in enumerate(options)]\n' + '    format_data = {\n        "options": options,\n        "correct_key": correct_key,\n        "context": context_variant,\n    }\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_matrix", "--node", "mat_g1_na_q1_0"],
        expected_check="§4/§1C (the flagged option must match the answer key)",
        expect_output_contains=["mcq_correct_value_mismatch"],
        baseline_must_not_contain=["mcq_correct_value_mismatch"],
    ),
    # Per-problem integrity: cheap to plant, and each guards something a pupil would meet
    # directly -- a blank question, a missing key, a formatter that is not what was asked for.
    Mutation(
        name="blank_question_text",
        asserts=["question_text_presence"],
        description="Serve an empty stem. The pupil is shown options and no question.",
        edits={
            "backend/app/practice_gen/formatters/textual/fmt_mcq.py": (
                '    format_data = {\n        "options": options,\n        "correct_key": correct_key,\n        "context": context_variant,\n    }\n',
                '    question_text = ""  # planted mutation: blank stem\n' + '    format_data = {\n        "options": options,\n        "correct_key": correct_key,\n        "context": context_variant,\n    }\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_matrix", "--node", "mat_g1_na_q1_0"],
        expected_check="§1C (a served problem must carry a question)",
        expect_output_contains=["question_text_presence"],
        baseline_must_not_contain=["question_text_presence"],
    ),
    Mutation(
        name="missing_correct_answer",
        asserts=["correct_answer_presence"],
        description=(
            "Serve a problem with no answer key at all. Nothing downstream can grade it, "
            "and the reviews and attestations that read rendered output would still pass."
        ),
        edits={
            "backend/app/practice_gen/formatters/textual/fmt_mcq.py": (
                # REPOINTED 2026-09-11, same cause as `answer_corruption` one file over:
                # the served field became `correct_answer=correct` when compare_pair's
                # MCQ presentation started offering whole comparison statements. Two
                # mutations anchored on that one line and the full table caught both.
                "        correct_answer=correct,\n        distractors=distractors,",
                "        correct_answer=None,  # planted mutation: no answer key\n        distractors=distractors,",
            )
        },
        command=["backend.app.practice_gen.validation.validate_matrix", "--node", "mat_g1_na_q1_0"],
        expected_check="§1C (a served problem must carry an answer key)",
        expect_output_contains=["correct_answer_presence"],
        baseline_must_not_contain=["correct_answer_presence"],
    ),
    Mutation(
        name="formatter_route_mismatch",
        asserts=["formatter_match"],
        description=(
            "Return a route name that is not the formatter that was requested. The Lab and "
            "the matrix both believe they pinned one formatter while another was served -- "
            "which is how a per-formatter sweep can validate content nobody asked for."
        ),
        edits={
            "backend/app/practice_gen/formatters/textual/fmt_mcq.py": (
                '        format="mcq",\n        format_data=format_data,',
                '        format="cloze",  # planted mutation: route lies about the formatter\n        format_data=format_data,',
            )
        },
        command=["backend.app.practice_gen.validation.validate_matrix", "--node", "mat_g1_na_q1_0"],
        expected_check="§1C (the served route must be the formatter that was requested)",
        expect_output_contains=["formatter_match"],
        baseline_must_not_contain=["formatter_match"],
    ),
    Mutation(
        name="stem_declares_the_answer",
        asserts=["answer_leak_in_stem"],
        description=(
            "Append 'It is <answer>.' to a counting stem. THIS EXACT PLANT SURVIVED on "
            "2026-08-26: §1F fires only when the answer is the stem's sole numeric datum, "
            "and '66, 67, 68, 69, ___? It is 70.' carries five numbers, so the check "
            "declined it by design. The narrowness was deliberate -- the wider form fired "
            "on 3,702 well-formed identity facts -- so the hole was closed with a SECOND, "
            "independent path that asks whether the answer is DECLARED rather than merely "
            "present. Verified silent across 906 renders before being asserted."
        ),
        edits={
            "backend/app/practice_gen/formatters/textual/fmt_mcq.py": (
                "        question_text = _build_pure_question(ctx)\n",
                '        question_text = f"{_build_pure_question(ctx)} It is {ctx.correct_answer}."\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_matrix", "--node", "mat_g1_na_q1_0"],
        expected_check="§1F (a stem may not state its own answer)",
        expect_output_contains=["answer_leak_in_stem", "states the answer outright"],
        baseline_must_not_contain=["states the answer outright"],
    ),
    Mutation(
        name="single_attester_identity",
        asserts=["attester_plurality_6H"],
        description=(
            "Stamp one identity on every attestation record, as a single pass over the "
            "table would. §5 has enforced reviewer plurality since it was written; "
            "attestation had no equivalent because all 173 records carried NO identity "
            "field at all -- so independence was uncheckable on a surface four times "
            "larger than §5's. §6G caps how many verdicts one BATCH may hold, which stops "
            "one record covering the table, but nothing stopped one agent filing every "
            "batch: the author-verifying-itself structure the blind role exists to break."
        ),
        # MIGRATED 2026-09-12 off the live corpus. This plant used to edit a real
        # agent-authored review file, which bound its proof to bytes Phase 1 may not
        # read and the fingerprint does not cover, and made it unprovable on a fresh
        # clone. It now plants into an isolated corpus built from live renders; the
        # driver runs a CLEAN build first, so every run carries its own positive
        # control. See tests/isolated_corpus.py.
        edits={
            "tests/isolated_corpus.py": (
                'PLANT: Optional[str] = None\n',
                "PLANT: Optional[str] = 'single_attester'\n",
            )
        },
        command=["tests.isolated_corpus", "--gate", "attestation"],
        expected_check="§6H (an Attester identity may not cover more than one dispatch)",
        expect_output_contains=["isolated_plant_attestation", 'attester plurality:'],
        baseline_must_not_contain=["isolated_plant_attestation", "FAIL isolated_control_attestation"],
    ),
    Mutation(
        name="attester_without_evidence",
        asserts=["attester_evidence_6G"],
        description=(
            "Break all three evidence branches of §6G on three live verdicts in one "
            "record: reasoning removed, PROVIDED with no seed named, and a seed cited "
            "that is absent from the record's own packet. `template_attestation` proved "
            "the skeleton-cluster path only, so the branch that asks a verdict to LOCATE "
            "what it saw was unproven on a 787-verdict surface."
        ),
        # MIGRATED 2026-09-12 off the live corpus. This plant used to edit a real
        # agent-authored review file, which bound its proof to bytes Phase 1 may not
        # read and the fingerprint does not cover, and made it unprovable on a fresh
        # clone. It now plants into an isolated corpus built from live renders; the
        # driver runs a CLEAN build first, so every run carries its own positive
        # control. See tests/isolated_corpus.py.
        edits={
            "tests/isolated_corpus.py": (
                'PLANT: Optional[str] = None\n',
                "PLANT: Optional[str] = 'attester_no_evidence'\n",
            )
        },
        command=["tests.isolated_corpus", "--gate", "attestation"],
        expected_check="§6G (a verdict must show its work and name the seeds that show it)",
        expect_output_contains=["isolated_plant_attestation", "names no seed in 'seeds_showing_it'"],
        baseline_must_not_contain=["isolated_plant_attestation", "FAIL isolated_control_attestation"],
    ),
    Mutation(
        name="withdrawn_attestation",
        asserts=["capability_unattested_6F"],
        description=(
            "Delete one declared capability's verdict from EVERY record that carries it. "
            "§6F's UNATTESTED branch reports zero on this tree, and 'everything is "
            "attested' and 'the check cannot see a gap' are different facts a passing run "
            "cannot tell apart. Removing it from the winning record alone would let an "
            "older record win and the capability would still read as attested -- the plant "
            "would land where behaviour does not change."
        ),
        # MIGRATED 2026-09-12 off the live corpus. This plant used to edit a real
        # agent-authored review file, which bound its proof to bytes Phase 1 may not
        # read and the fingerprint does not cover, and made it unprovable on a fresh
        # clone. It now plants into an isolated corpus built from live renders; the
        # driver runs a CLEAN build first, so every run carries its own positive
        # control. See tests/isolated_corpus.py.
        edits={
            "tests/isolated_corpus.py": (
                'PLANT: Optional[str] = None\n',
                "PLANT: Optional[str] = 'withdrawn_attestation'\n",
            )
        },
        command=["tests.isolated_corpus", "--gate", "attestation"],
        expected_check="§6F UNATTESTED (a declared capability nobody blind has judged)",
        expect_output_contains=["isolated_plant_attestation", 'is UNATTESTED (§6F)'],
        baseline_must_not_contain=["isolated_plant_attestation", "FAIL isolated_control_attestation"],
    ),
    Mutation(
        name="subtraction_pool_uncapped",
        asserts=['subtraction_candidate_pool_bounded'],
        description=(
            "Remove the enumerate-or-sample guard from subtraction's "
            "counting_back/taking_away branch, restoring the unbounded pair "
            "enumeration that made 49,994,955 _satisfies_regrouping calls at "
            "mat_g3_na_q2_4's max_minuend=9999 -- ~120s for one problem, and 42 of "
            "the 48 minutes a full validate_matrix run took."
        ),
        # Deliberately caught by a unit test, NOT a validator. That is the finding:
        # no §-check in the harness notices this bug. The tree-wide run sat at 48
        # minutes with one worker pegged for 42 of them and still reported
        # "151/151 pass, 0 findings". A complexity regression is invisible to every
        # assertion the matrix emits, so the test asserts predicate CALL COUNT --
        # deterministic, unlike wall-clock, which would be flaky under load.
        edits={
            "backend/app/practice_gen/dna/na/subtraction.py": (
                "        if max_minuend <= _EXHAUSTIVE_MINUEND_CEILING:\n"
                "            for a in range(lo_a, max_minuend + 1):\n",
                "        if True:  # planted mutation: pool cap removed\n"
                "            for a in range(lo_a, max_minuend + 1):\n",
            )
        },
        command=["pytest",
                 "tests/unit/test_subtraction_candidate_pool.py"
                 "::test_large_range_does_not_enumerate_the_whole_space",
                 "-q"],
        expected_check="candidate-pool budget (counting_back/taking_away)",
        expect_output_contains=["test_large_range_does_not_enumerate_the_whole_space"],
        baseline_must_not_contain=["test_large_range_does_not_enumerate_the_whole_space"],
    ),
    Mutation(
        name="grader_keys_a_value_answer",
        asserts=["grading_contract_10"],
        description=(
            "Send the portal's non-MCQ fallback back to comparing the submission against "
            "`correct_key`, the bug §10 caught: a `sort_order` answer of [10, 9, 8] was "
            "tested as \"[10, 9, 8]\" == \"A\", so a pupil who ordered the numbers "
            "correctly was told they were wrong. Four nodes served this."
        ),
        # Scoped to one node: validate_grade's --node-ids path is zero-tolerance (the
        # floor applies only to a full-tree run), so a single node both proves the check
        # and keeps the mutation to ~20s instead of the 13 minutes a full sweep costs.
        edits={
            "backend/app/routes/practice_router.py": (
                "                is_correct = answers_match(req.selected_answer, skeleton.get(\"correct_answer\"))\n",
                "                is_correct = (str(req.selected_answer).upper() == skeleton.get(\"correct_key\", \"A\").upper())\n",
            )
        },
        command=["backend.app.practice_gen.validation.validate_grade",
                 "--node-ids", "mat_g1_na_q1_4"],
        expected_check="§10 grading contract (a known-correct answer is graded correct)",
        expect_output_contains=["KNOWN-CORRECT && portal"],
        baseline_must_not_contain=["KNOWN-CORRECT"],
    ),
    Mutation(
        name="visual_payload_drops_required_key",
        asserts=["render_contract_floor_9"],
        description=(
            "Drop total_wholes from the FractionModel payload -- the key the React "
            "component needs to pre-render enough shapes for improper fractions. The "
            "assignment had genuinely been lost (the comment above it ended "
            "mid-sentence), shipping 7 broken payloads across 3 nodes."
        ),
        # Guards the §9 applicability change made in the same commit. §9 used to select
        # on `visual_type` alone and so reported 9 plain-text questions as broken
        # visuals; it now selects on is_visual, matching QuestionRenderer.jsx:44. This
        # mutation proves that narrowing did not stop it catching a REAL missing key on
        # a genuinely visual payload -- the failure mode of "fixing" a check by making
        # it look at less.
        #
        # REPOINTED 2026-09-11, and the reason is the whole point of this harness. The
        # plant used to drop `total_wholes`, which the hand-written REQUIRED_KEYS map
        # listed. When that map was replaced by a contract DERIVED from the component
        # AST (2026-09-11, one commit earlier), `total_wholes` stopped being required --
        # because `FractionModelInteractive` does not read it. The mutation went on
        # running, planting a bug §9 could no longer see, and SURVIVED: measured in a
        # pristine worktree at 950bc9a8, `0/1 mutations detected`, so BOTH §9 assertions
        # were unproven from the moment the contract became derived. That is cause two of
        # a surviving mutation -- the anchor moved out from under the check, not the
        # check breaking -- and the fix is to land the plant on a key the component
        # genuinely reads. `interaction_mode` is FractionModel's one derived-required
        # key, and the Pydantic model does not require it, so the payload is BUILT and
        # SERVED without it rather than raising at §4 first.
        edits={
            "backend/app/practice_gen/formatters/visual/fmt_fraction_model.py": (
                '    format_data: dict = {"visual_params": vp}\n',
                '    vp = {k: v for k, v in vp.items() if k != "interaction_mode"}  # planted mutation\n'
                '    format_data: dict = {"visual_params": vp}\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_render"],
        expected_check="§9 render contract (payload carries every key the component reads)",
        expect_output_contains=["FractionModel && interaction_mode"],
        baseline_must_not_contain=["FAIL render_contract"],
    ),
    Mutation(
        name="variant_coverage_silently_narrowed",
        asserts=["census", "census_variant_candidates"],
        description=(
            "Gut an applicability filter in _variant_coverage_candidates so the blind-"
            "review packets stop demonstrating variants they should. This is the failure "
            "mode §2I CANNOT see: it caps unproducible declarations from above, so "
            "dropping candidates makes it report FEWER findings and read as progress."
        ),
        # Measured before this gate existed: gutting two filters took candidates
        # 983 -> 932 and §2I 21 -> 19, and validate_compat still exited 0 printing
        # "13/13 check groups passed". Narrowing what a check looks at is both a
        # legitimate fix and a silent way to fake one; the §7 floor is what tells them
        # apart. Aimed at the census, not §2I, precisely because §2I gets QUIETER here.
        edits={
            "backend/app/practice_gen/validation/judgment_packets.py": (
                '    return bounds.get("task_type") != "estimate"\n',
                '    return False  # planted mutation: coverage silently narrowed\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_census"],
        expected_check="§7 census (variant coverage did not shrink)",
        expect_output_contains=["variant_candidates && below the floor"],
        baseline_must_not_contain=["variant_candidates && below the floor"],
    ),
    Mutation(
        name="single_formatter_unreachable",
        asserts=["formatters_reachable"],
        description=(
            "Make ONE more advertised formatter unreachable: cloze stops being servable on "
            "the patterns lcs that advertise it. When §2C had a floor, a regression smaller "
            "than its headroom passed; the floor is gone (owner ruling 53), so one new "
            "(lc, formatter) pair must fail by name. Scoped to the two lcs the plant reaches "
            "(measured in-process 2026-10-17: mat_g1_na_q3_7, mat_g2_na_q2_9)."
        ),
        edits={
            "backend/app/practice_gen/compatibility.py": (
                '        "pattern_sequence": {"task_type": ["find_next"], '
                '"ask_type": ["next", "missing"]},\n',
                '        "pattern_sequence": {"task_type": ["find_next"], '
                '"ask_type": ["next", "missing"]},\n'
                '        "cloze": {"task_type": ["__planted_never__"]},  # planted mutation\n',
            ),
        },
        # SCOPED 2026-10-17 (owner ruling 53): formatters_reachable has no floor now, so the six
        # standing pairs make the unscoped baseline red. Proven on an lc whose baseline is clean
        # and which the plant reaches (Mandate 5).
        command=["backend.app.practice_gen.validation.validate_compat", "--only", "reachable",
                 "--node-ids", "mat_g1_na_q3_7,mat_g2_na_q2_9"],  # measured: the 2 lcs it reaches
        expected_check="§2C (an advertised formatter must be reachable on the student path)",
        expect_output_contains=["FAIL formatters_reachable", "advertises 'cloze'"],
        baseline_must_not_contain=["advertises 'cloze'"],
    ),
    Mutation(
        name="single_advertised_formatter_unreachable",
        asserts=["formatters_reachable"],
        description=(
            "Owner ruling 69: an lc that advertises ONE formatter is checked too. Make the "
            "student path serve cloze in place of ruler_measure, the only formatter "
            "mat_g1_mg_q2_0 advertises (cloze is its DNA's, unadvertised there): the shape of "
            "mat_g1_mg_q2_1 before 2026-10-21, which the removed `len(advertised) < 2: "
            "continue` hid. Removing ruler_measure alone does not reach the check -- the lc "
            "then serves nothing and falls below the sample quorum (measured 40/40 raise)."
        ),
        edits={
            "backend/app/services/orchestrator.py": (
                "            available = compose_for_node(node_id, available)\n",
                "            available = (['cloze'] if node_id == 'mat_g1_mg_q2_0' "
                "else compose_for_node(node_id, available))  # planted mutation\n",
            ),
        },
        command=["backend.app.practice_gen.validation.validate_compat", "--only", "reachable",
                 "--node-ids", "mat_g1_mg_q2_0"],
        expected_check="§2C (an advertised formatter must be reachable, single-formatter lcs included)",
        expect_output_contains=["FAIL formatters_reachable", "advertises 'ruler_measure'"],
        baseline_must_not_contain=["advertises 'ruler_measure'"],
    ),
    Mutation(
        name="nyk_plural_passes_vocab_gate",
        asserts=["vocabulary_gating"],
        description=(
            "Owner ruling 68: a NOT_YET_KNOWN term is forbidden in its inflected forms. Restore "
            "the symmetry hint 'A quarter turn moves it like 15 minutes on a clock' on Grade 1 "
            "(mat_g1_mg_q4_0 lists 'minute' NOT_YET_KNOWN). It rendered on 40 of 40 student "
            "seeds with §1D green, because the whole-word match did not take 'minutes' for "
            "'minute' (measured 2026-10-21)."
        ),
        edits={
            "backend/app/practice_gen/dna/mg/symmetry_slides.py": (
                "            fill(\"A quarter turn turns it a quarter of the way around.\", "
                "_src=('concept',)),\n",
                "            fill(\"A quarter turn moves it like 15 minutes on a clock.\", "
                "_src=('concept',)),  # planted mutation\n",
            ),
        },
        command=["backend.app.practice_gen.validation.validate_matrix", "--node", "mat_g1_mg_q4_0"],
        expected_check="§1D (vocabulary gating, including a NOT_YET_KNOWN term's inflected forms)",
        expect_output_contains=["NOT_YET_KNOWN", "'minute'"],
        baseline_must_not_contain=["NOT_YET_KNOWN"],
    ),
    Mutation(
        name="refused_route_predicate_ignores_curriculum",
        asserts=["lab_portal_equivalence"],
        description=(
            "Owner ruling 70: formatter_refused_at_node refuses a formatter whose caps on an "
            "axis the competency leaves undecided name only values the curriculum has not "
            "reached. Drop that branch and mat_g1_mg_q4_4's time_reading/cloze and /mcq (caps "
            "task_type=['elapsed_time'], gated to G2 Q4) become obligations again, which "
            "production refuses -- the Lab route raises on them, as it did on 2026-10-21 "
            "before the predicate learned the rule."
        ),
        edits={
            "backend/app/practice_gen/validation/validate_matrix.py": (
                "        if (isinstance(allowed_vals, list) and allowed_vals\n"
                "                and not any(is_variant_available_at(dna_name, var_name, str(v), grade, quarter)\n",
                "        if (False and isinstance(allowed_vals, list) and allowed_vals  # planted mutation\n"
                "                and not any(is_variant_available_at(dna_name, var_name, str(v), grade, quarter)\n",
            ),
        },
        command=["backend.app.practice_gen.validation.validate_compat", "--only", "equivalence"],
        expected_check="§2 lab_portal_equivalence (every obligation route is servable by the Lab)",
        expect_output_contains=["FAIL lab_portal_equivalence", "mat_g1_mg_q4_4/time_reading"],
        baseline_must_not_contain=["FAIL lab_portal_equivalence"],
    ),
    Mutation(
        name="refused_route_predicate_reads_sentinel_literally",
        asserts=["obligation_rejections_refused_11"],
        description=(
            "Owner rulings 70 and 72: formatter_refused_at_node asks about a composite scope "
            "sentinel as the set of its members, read from the DNA's own scope_members table. "
            "Read it literally again and mat_g1_na_q1_7's addition/number_bond (bound "
            "task_type='models_strategies', which number_bond's caps never list) becomes a "
            "rejection that production serves -- the silent narrowing that, on 2026-10-21, "
            "kept 26 advertised, served routes out of §1 and §11 with no check failing."
        ),
        edits={
            "backend/app/practice_gen/validation/validate_matrix.py": (
                "        members = dna.expand_scope(var_name, bound_val, grade)\n"
                "        if members is not None:\n",
                "        members = dna.expand_scope(var_name, bound_val, grade)\n"
                "        if False and members is not None:  # planted mutation\n",
            ),
        },
        command=["backend.app.practice_gen.validation.validate_obligations", "--only", "rejections"],
        expected_check="§11 (every predicate rejection is refused by production)",
        expect_output_contains=["FAIL obligation_rejections_refused_11",
                                "mat_g1_na_q1_7 [addition / number_bond]"],
        baseline_must_not_contain=["FAIL obligation_rejections_refused_11"],
    ),
    Mutation(
        name="reverse_check_reads_sentinel_literally",
        asserts=["reverse_compatibility_check"],
        description=(
            "Owner ruling 73: §1C-reverse requests a composite scope sentinel as a must-raise "
            "only when the formatter shows NONE of its members. Read it literally again and "
            "task_type='models_strategies' with cloze on mat_g1_na_q1_7 (caps: counting_up, "
            "putting_together -- both its members) becomes a must-raise the orchestrator "
            "correctly serves: the 32 false findings on 7 addition lcs of 2026-10-21."
        ),
        edits={
            "backend/app/practice_gen/validation/validate_matrix.py": (
                "        if members is not None and {str(m) for m in members} & allowed:\n",
                "        if False and members is not None and {str(m) for m in members} & allowed:  # planted mutation\n",
            ),
        },
        command=["backend.app.practice_gen.validation.validate_matrix", "--node", "mat_g1_na_q1_7"],
        expected_check="§1C-reverse (a sentinel the formatter can serve in part is not a must-raise)",
        expect_output_contains=["reverse_compatibility_check",
                                "requesting excluded variant task_type='models_strategies'"],
        baseline_must_not_contain=["reverse_compatibility_check"],
    ),
    # ---- §6's Phase 1 band: the four refs that were unproven while 75 findings sat
    # ---- under them. Mandate 3 -- a gate you are about to clear findings under has to
    # ---- be shown to work first. All four run the artifact-free half (0.1s, not 9.9s).
    Mutation(
        name="declarations_out_of_sync",
        asserts=["capability_declarations_in_sync_6"],
        description=(
            "Edit the HAND-AUTHORED declarations without rebuilding the graph §6 reads. "
            "data/knowledge_graph_g1_3.json is a build artifact of "
            "scripts/rebuild_knowledge_graph.py over data/skeletons/vocab_annotation.json, "
            "and nothing checked the two agreed -- so an author who edits the source and "
            "forgets the rebuild has §6 validate a stale copy indefinitely, while §6's own "
            "'no requires declaration' message points them at the file the validator does "
            "not read. Found because `clause_not_in_competency` planted here first and "
            "SURVIVED: the plant never reached the code the validator runs."
        ),
        edits={
            "data/skeletons/vocab_annotation.json": (
                '"id": "half_turn",\n          "clause": "half turn"',
                '"id": "half_turn",\n          "clause": "half rotation"',
            ),
        },
        # --integrity-only since 2026-10-17 (owner ruling 53): the five standing Phase 1
        # content findings no longer sit under a floor, so this INTEGRITY proof reports
        # integrity labels only (Mandate 5).
        command=["backend.app.practice_gen.validation.validate_capability", "--phase", "1", "--integrity-only"],
        expected_check="§6 (the declarations validated are the ones an author wrote)",
        expect_output_contains=["mat_g1_mg_q4_0 && does not match"],
        baseline_must_not_contain=["does not match"],
    ),
    Mutation(
        name="stale_generated_graph",
        asserts=["capability_declarations_in_sync_6"],
        description=(
            "Drift the generated graph from a fresh build of its skeleton in a field the "
            "sync gate did not compare. It checked `requires` and `requires_ignore` only, "
            "and the graph on disk at 8cb8dd22 differed in `cumulative_concepts` on 18 "
            "nodes -- the ground truth §1D's NOT_YET_KNOWN gating is judged against. The "
            "gate now rebuilds the skeleton in memory and compares every field, because a "
            "hand-picked field list goes stale the moment the builder derives something "
            "new."
        ),
        edits={},
        apply_fn=lambda: _plant_stale_generated_graph(),
        # --integrity-only since 2026-10-17 (owner ruling 53): the five standing Phase 1
        # content findings no longer sit under a floor, so this INTEGRITY proof reports
        # integrity labels only (Mandate 5).
        command=["backend.app.practice_gen.validation.validate_capability", "--phase", "1", "--integrity-only"],
        expected_check="§6 (the generated graph matches a fresh build, in every field)",
        expect_output_contains=[f"{_STALE_GRAPH_NODE} && 'cumulative_concepts'"],
        baseline_must_not_contain=[f"{_STALE_GRAPH_NODE} && 'cumulative_concepts'"],
    ),
    Mutation(
        name="unsanctioned_requires_ignore",
        asserts=["requires_ignore_locked_6B"],
        description=(
            "Add a word to a node's `requires_ignore` without sanctioning it in "
            "data/skeletons/requires_ignore.lock.json. Ignoring a competency word is a "
            "curriculum ruling only a human may make, and it is also the free half of "
            "§6B's own remedy -- 'declare the requirement, or list the word in "
            "requires_ignore' -- so without the lock an agent can silence a coverage "
            "finding by waiving the competency instead of serving it."
        ),
        edits={},
        apply_fn=lambda: _plant_unsanctioned_requires_ignore(),
        # --integrity-only since 2026-10-17 (owner ruling 53): the five standing Phase 1
        # content findings no longer sit under a floor, so this INTEGRITY proof reports
        # integrity labels only (Mandate 5).
        command=["backend.app.practice_gen.validation.validate_capability", "--phase", "1", "--integrity-only"],
        expected_check="§6B (requires_ignore is human-authored ground truth)",
        expect_output_contains=[f"{_IGNORE_LOCK_NODE} && does not match"],
        baseline_must_not_contain=[f"{_IGNORE_LOCK_NODE} && does not match"],
    ),
    Mutation(
        name="frontend_contract_key_unserved",
        asserts=["render_contract_floor_9"],
        description=(
            "Make a React component read a params key no payload supplies. Until "
            "2026-09-11 the contract §9 checks against was a HAND-WRITTEN key map in "
            "tests/frontend_contract_auditor.py, so a component that started reading a "
            "new key was covered only if someone remembered to add it there -- and "
            "measured that day it had drifted 35 keys away from the components it "
            "claimed to mirror. The map is now derived from the component AST, so this "
            "plant is reached the moment it is written, with no list to update."
        ),
        edits={
            "frontend/src/components/VisualSkeletons.jsx": (
                "export function GridAreaInteractive({ params, onAnswer, disabled }) {\n"
                "  const { grid_size, correct_count, width, height, shape_type, cols, rows } = params || {};",
                "export function GridAreaInteractive({ params, onAnswer, disabled }) {\n"
                "  const { grid_size, correct_count, width, height, shape_type, cols, rows } = params || {};\n"
                f"  const plantedContractKey = params.{_FRONTEND_PLANT_KEY};  // planted mutation\n"
                "  void plantedContractKey;",
            ),
        },
        command=["backend.app.practice_gen.validation.validate_render"],
        expected_check="§9 (the payload carries every key the component reads)",
        expect_output_contains=[_FRONTEND_PLANT_KEY],
        baseline_must_not_contain=[_FRONTEND_PLANT_KEY],
    ),
    Mutation(
        name="clause_not_in_competency",
        asserts=["capability_provenance_6A"],
        description=(
            "Re-word a declared clause so the competency no longer contains it. §6A is the "
            "half of the tiling rule that blocks INVENTION: without it an agent can declare "
            "a requirement MATATAG never wrote, and §6C will then report it as provided or "
            "not as if it were real. Plants in the declarations themselves, which is where "
            "the defect would live."
        ),
        edits={
            # The GENERATED graph, not the hand-authored source: `get_node_info` reads
            # data/knowledge_graph_g1_3.json, which scripts/rebuild_knowledge_graph.py
            # builds from vocab_annotation.json. Planting in the source made this
            # mutation SURVIVE -- it never reached the code the validator runs
            # (Mandate 2, second cause). That the two can disagree at all is now its own
            # gate: `declarations_out_of_sync`.
            "data/knowledge_graph_g1_3.json": (
                '"id": "half_turn",\n          "clause": "half turn"',
                '"id": "half_turn",\n          "clause": "half somersault"',
            ),
        },
        # --integrity-only since 2026-10-17 (owner ruling 53): the five standing Phase 1
        # content findings no longer sit under a floor, so this INTEGRITY proof reports
        # integrity labels only (Mandate 5).
        command=["backend.app.practice_gen.validation.validate_capability", "--phase", "1", "--integrity-only"],
        expected_check="§6A (a declared clause must be a literal substring of the competency)",
        expect_output_contains=["half somersault && does not appear in the node's competency"],
        baseline_must_not_contain=["does not appear in the node's competency"],
    ),
    Mutation(
        name="competency_word_uncovered",
        asserts=["capability_coverage_6B"],
        description=(
            "Delete a requirement so a competency word is covered by no clause. §6B is the "
            "half of the tiling rule that blocks OMISSION -- the loophole that guts the "
            "whole design, because an agent that cannot render 'half turn' could simply not "
            "declare it and §6C would pass trivially. mat_g1_mg_q4_0's competency names "
            "'half turn' explicitly."
        ),
        edits={
            "data/knowledge_graph_g1_3.json": (
                '        {\n          "kind": "range",\n          "id": "half_turn",\n'
                '          "clause": "half turn"\n        },\n',
                '',
            ),
        },
        # --integrity-only since 2026-10-17 (owner ruling 53): the five standing Phase 1
        # content findings no longer sit under a floor, so this INTEGRITY proof reports
        # integrity labels only (Mandate 5).
        command=["backend.app.practice_gen.validation.validate_capability", "--phase", "1", "--integrity-only"],
        expected_check="§6B (every content word of the competency is covered by some clause)",
        expect_output_contains=["mat_g1_mg_q4_0 && are covered by no requirement"],
        baseline_must_not_contain=["are covered by no requirement"],
    ),
    Mutation(
        name="capability_provider_unregistered",
        asserts=["capability_provision_6C"],
        description=(
            "Remove a capability's provider entry entirely. §6C is what converts 'an agent "
            "decided this node was too hard' into a named build item, and it was unproven "
            "while 74 §6D findings sat next to it. `0_and_5` is chosen because its entry is "
            "a genuine variant provider -- ('pair', '0 and 5') on compose_decompose_to_10 -- "
            "so deleting it moves a SATISFIED capability into the unprovided branch, which "
            "is the transition the check exists to notice."
        ),
        edits={
            "backend/app/practice_gen/validation/validate_capability.py": (
                "    '0_and_5': {'variants': [('pair', '0 and 5'), "
                "('pair', 'all ways to make 5')]},\n",
                "    # planted mutation: provider entry deleted\n",
            ),
        },
        # Scoped since 2026-10-17 (owner ruling 53): the five standing Phase 1 content
        # findings no longer sit under a floor, so this CONTENT proof runs on the lc the
        # plant reaches, whose baseline is clean (Mandate 5).
        command=["backend.app.practice_gen.validation.validate_capability", "--phase", "1", "--node-ids", "mat_g1_na_q1_6"],
        expected_check="§6C (every declared capability maps to something the node can produce)",
        expect_output_contains=["'0_and_5' && register it in CAPABILITY_PROVIDERS"],
        baseline_must_not_contain=["'0_and_5' && register it in CAPABILITY_PROVIDERS"],
    ),
    Mutation(
        name="provider_is_only_a_bounds_catch_all",
        asserts=["capability_nondiscriminating_bounds_6E"],
        description=(
            "Strip an entry's formatters so its only remaining provider is the 27-key "
            "`bounds` list that 474 of 484 entries carry verbatim. §6E is §6D's twin -- §6D "
            "catches the generic FORMATTER escape, §6E the generic BOUNDS escape -- and it "
            "was the unproven one. A catch-all shared by all but ten entries makes no claim "
            "about any capability in particular, so it must not rescue one."
        ),
        edits={
            "backend/app/practice_gen/validation/validate_capability.py": (
            # Repointed 2026-09-09: '1st' moved onto a SPECIFIC bounds list
            # (['ordinal_range', 'max_ordinal']) when the ordinal band was cleared,
            # so it no longer carries the catch-all this mutation needs.
            # 'range_up_to_100' does, and mat_g1_na_q1_0 reaches it by a specific
            # formatter today.
                "    'range_up_to_100': {'formatters': ['cloze', 'emoji_pictorial', 'mcq', 'number_line_read'], 'bounds': ['range', 'max_value', 'max_count', 'max_sum', 'max_minuend', 'minuend_max', 'max_product', 'max_result', 'max_total', 'max_subtrahend', 'min_minuend', 'min_subtrahend', 'min_a', 'ordinal_range', 'digit_count', 'operand_digits', 'skip_interval', 'skip_pool', 'denominators', 'table', 'tables', 'max_ordinal', 'factors', 'products', 'minuends', 'subtrahends', 'addends']},\n",
                "    'range_up_to_100': {'bounds': ['range', 'max_value', 'max_count', 'max_sum', 'max_minuend', 'minuend_max', 'max_product', 'max_result', 'max_total', 'max_subtrahend', 'min_minuend', 'min_subtrahend', 'min_a', 'ordinal_range', 'digit_count', 'operand_digits', 'skip_interval', 'skip_pool', 'denominators', 'table', 'tables', 'max_ordinal', 'factors', 'products', 'minuends', 'subtrahends', 'addends']},\n",
            ),
        },
        # Scoped since 2026-10-17 (owner ruling 53): the five standing Phase 1 content
        # findings no longer sit under a floor, so this CONTENT proof runs on the lc the
        # plant reaches, whose baseline is clean (Mandate 5).
        command=["backend.app.practice_gen.validation.validate_capability", "--phase", "1", "--node-ids", "mat_g1_na_q1_0"],
        expected_check="§6E (a `bounds` catch-all most of the table shares is not a provider)",
        expect_output_contains=["'range_up_to_100' && only reachable provider is a `bounds` catch-all"],
        baseline_must_not_contain=["only reachable provider is a `bounds` catch-all"],
    ),
    Mutation(
        name="contract_check_declares_no_phase",
        asserts=["check_phase_registry_8"],
        description=(
            "Drop a registered check's phase from _manifest.CHECK_PHASE. `run_all "
            "--phase N` selects stages by that registry, so a ref with no phase is "
            "omitted from EVERY band -- and the two-direction tripwire still passes, "
            "because it only ever compares the refs that ran against the refs expected "
            "for the band that ran. A check that runs in no phase stops running the "
            "moment anyone runs a phase, silently. Measured 2026-09-09, before the "
            "registry went harness-wide: 28 of 35 refs were in exactly this state."
        ),
        edits={
            "backend/app/practice_gen/validation/_manifest.py": (
                '    "§9": 1,\n',
                '    # planted mutation: §9 phase removed\n',
            ),
        },
        command=["pytest", "tests/unit/test_coverage_selfcheck.py", "-q", "-p", "no:cacheprovider"],
        expected_check="§8 (every contract check declares the phase it runs in)",
        expect_output_contains=["test_every_contract_check_declares_the_phase_it_runs_in"],
        baseline_must_not_contain=["test_every_contract_check_declares_the_phase_it_runs_in"],
    ),
    # ---- §8's own four extra directions ------------------------------------------
    #
    # §8 is the gate that measures whether the other gates are real, so the one thing it
    # may not be is unproven itself. Its first direction (inventoried, unproven, not
    # excused) is `coverage_map_gap` above; these four cover the rest. All are cheap --
    # validate_coverage parses source and imports the validation package, no generation.
    #
    # ALL EIGHT §8 MUTATIONS RUN A UNIT TEST, NOT `validate_coverage` (2026-09-17)
    # ---------------------------------------------------------------------------
    # Their live catcher used to be `validate_coverage` itself, and every one of them
    # scored INVALID rather than DETECTED, because that command's baseline exits 1. This
    # was the SELF-REFERENCE DEADLOCK named in the plan: §8 is red because these labels
    # are unproven, and these labels are unproven because §8 is red. The documented
    # delete-and-rerun remedy was executed on 2026-09-16 and 3 of 4 attempts stayed
    # INVALID -- re-running does not break a circle.
    #
    # `tests/unit/test_coverage_selfcheck.py` drives the REAL `validate_coverage_tagged`
    # over the REAL tree with ONE thing stubbed: `_proof_state`. Measured 2026-09-17, all
    # 10 of §8's errors lived in the three proof-state families and the five bookkeeping
    # families these mutations target carried zero, so stubbing that one seam yields a
    # clean control without touching the code a plant has to travel.
    #
    # WHAT IT TRADES: these prove the bookkeeping directions against a coverage state in
    # which proof records are ASSUMED CURRENT. §8's execution accounting -- a record that
    # fails verification, a per-label stale digest, `never_executed` vs
    # `proof_does_not_hold` -- is stubbed out and stays provable only against a green live
    # corpus. Same trade H-03's row already names for the stage-ledger mutations, and it
    # is recorded in `docs/pgen_contract.md` and the test module's docstring.
    Mutation(
        name="allowlist_keeps_a_paid_debt",
        asserts=["assertion_allowlist_paid_8"],
        description=(
            "Park an assertion that IS proven on the unproven allowlist. The allowlist is "
            "a debt register whose only permitted direction is down; an entry left on it "
            "after its mutation was written overstates the remaining deficit and, worse, "
            "makes the register unreadable as a work queue."
        ),
        edits={
            "backend/app/practice_gen/validation/validate_coverage.py": (
                '    # ---- §1* validate_matrix ---',
                '    "vocabulary_gating":            "planted mutation: this label IS proven",\n'
                '    # ---- §1* validate_matrix ---',
            ),
        },
        command=["pytest", "tests/unit/test_coverage_selfcheck.py", "-q", "-p", "no:cacheprovider"],
        expected_check="§8 (an allowlisted assertion a mutation now proves)",
        expect_output_contains=["test_the_allowlist_holds_no_paid_debt"],
        baseline_must_not_contain=["test_the_allowlist_holds_no_paid_debt"],
    ),
    Mutation(
        name="allowlist_names_a_phantom_label",
        asserts=["assertion_allowlist_phantom_8"],
        description=(
            "Add an allowlist entry for a label no check site emits. Two entries of "
            "exactly this shape were found on 2026-09-08 when the inventory was widened: "
            "`node_to_dna_presence` (the emitted label is `NODE_TO_DNA_presence`) and "
            "`scalar_1_0_reach` (no site emits it at all). Both had read as accounted-for "
            "debt since 2026-08-28 while excusing nothing, and the real labels sat outside "
            "the inventory entirely."
        ),
        edits={
            "backend/app/practice_gen/validation/validate_coverage.py": (
                '    # ---- §1* validate_matrix ---',
                '    "worker_crash_typo":            "planted mutation: nothing emits this",\n'
                '    # ---- §1* validate_matrix ---',
            ),
        },
        command=["pytest", "tests/unit/test_coverage_selfcheck.py", "-q", "-p", "no:cacheprovider"],
        expected_check="§8 (an allowlist entry naming a label nothing emits)",
        expect_output_contains=["test_the_allowlist_names_no_phantom_label"],
        baseline_must_not_contain=["test_the_allowlist_names_no_phantom_label"],
    ),
    Mutation(
        name="mutation_asserts_an_unknown_label",
        asserts=["assertion_asserts_unknown_8"],
        description=(
            "Misspell a `Mutation.asserts` label. `asserts` is free text, so a typo marks "
            "a label proven that nothing emits while the REAL label quietly falls back "
            "into the unproven set -- the same defect as a phantom allowlist entry, "
            "entered from the mutation side. Plants in the harness rather than the "
            "pipeline because the harness's own bookkeeping is what §8 audits."
        ),
        edits={
            "tests/mutation_harness.py": (
                '        asserts=[\'option_placement\'],\n',
                '        asserts=[\'option_placementt\'],  # planted mutation\n',
            ),
        },
        command=["pytest", "tests/unit/test_coverage_selfcheck.py", "-q", "-p", "no:cacheprovider"],
        expected_check="§8 (a mutation asserting a label no validator declares)",
        expect_output_contains=["test_no_mutation_asserts_a_label_nothing_declares"],
        baseline_must_not_contain=["test_no_mutation_asserts_a_label_nothing_declares"],
    ),
    Mutation(
        name="undeclared_check_reports_itself",
        asserts=["assertion_undeclared_check_8"],
        description=(
            "Add a check that prints its own `  FAIL <label>` line without declaring the "
            "label in its module's ASSERTIONS. This is the discovery direction: without "
            "it, the DECLARED half of the inventory is only as complete as whoever last "
            "edited a validator remembered to make it, and a new gate could be added, "
            "never proven, and never counted as unproven either."
        ),
        edits={
            "backend/app/practice_gen/validation/validate_census.py": (
                '        print(f"  FAIL census ({len(errors)} floor(s) breached):")\n',
                '        print(f"  FAIL census ({len(errors)} floor(s) breached):")\n'
                '        print("  FAIL undeclared_planted_check: nobody declared me")\n',
            ),
        },
        command=["pytest", "tests/unit/test_coverage_selfcheck.py", "-q", "-p", "no:cacheprovider"],
        expected_check="§8 (a printed FAIL label no module declares)",
        expect_output_contains=["test_every_printed_fail_label_is_declared"],
        baseline_must_not_contain=["test_every_printed_fail_label_is_declared"],
    ),
    Mutation(
        name="emoji_pictorial_draws_a_different_operation",
        asserts=["answer_key_integrity"],
        description=(
            "Put back the silent default `operation = ctx.dna_concept if ctx.dna_concept "
            "in ('addition', 'subtraction') else 'addition'`, which is how "
            "fmt_emoji_pictorial stood until 2026-09-11. Pointed at a multiplication "
            "node it then draws a + b items beside an answer keyed a x b: a PICTURE that "
            "contradicts its own key, on the two grade-2 nodes whose competencies are "
            "stated entirely in groups. Declaring a visual formatter compatible with a "
            "DNA it has no branch for does not make it render that DNA -- it makes it "
            "render something else, which is the same lesson fmt_number_line's money "
            "branch records."
        ),
        edits={
            "backend/app/practice_gen/formatters/visual/fmt_emoji_pictorial.py": (
                "        operation = ctx.dna_concept\n"
                '        a = values.get("a", 3)\n',
                "        operation = ctx.dna_concept if ctx.dna_concept in (\"addition\", \"subtraction\") else \"addition\"  # planted mutation\n"
                '        a = values.get("a", 3)\n',
            ),
        },
        command=["backend.app.practice_gen.validation.validate_matrix",
                 "--node", "mat_g2_na_q3_0"],
        expected_check="§1E answer-key integrity (the picture's arithmetic is the item's)",
        expect_output_contains=["emoji_pictorial && answer_key_integrity"],
        baseline_must_not_contain=["answer_key_integrity"],
    ),
    Mutation(
        name="number_line_drops_its_jumps",
        asserts=[],
        description=(
            "Stop the multiplication number-line payload carrying the jumps its own stem "
            "promises -- the state the pipeline was in until 2026-09-11, when it rendered "
            "'Starting at 0, taking 2 equal jumps of 9 on the number line lands on ___' "
            "over a line with a single dot on it. "
            "Caught by a UNIT TEST, not by a validator, and that is the finding: the "
            "React component reads jump_count/jump_size inside a branch, so the derived "
            "frontend contract classes them CONDITIONAL and §9 -- which enforces "
            "unconditional keys only -- cannot see their absence. §1G checks that a "
            "DECLARED run of jumps is consistent; nothing but this test checks that a "
            "competency naming the medium still gets one."
        ),
        edits={
            "backend/app/practice_gen/formatters/visual/fmt_number_line.py": (
                '        "jump_from": start,\n'
                '        "jump_size": a,\n'
                '        "jump_count": b,\n',
                "        # planted mutation: the medium the competency names, undeclared\n",
            ),
        },
        command=["pytest",
                 "tests/unit/test_media_the_competency_names.py"
                 "::test_multiplication_number_line_carries_its_jumps",
                 "-q"],
        expected_check="the payload draws the medium mat_g2_na_q3_1 names",
        expect_output_contains=["test_multiplication_number_line_carries_its_jumps"],
        baseline_must_not_contain=["test_multiplication_number_line_carries_its_jumps"],
    ),
    Mutation(
        name="number_line_jumps_land_elsewhere",
        asserts=["visual_payload"],
        description=(
            "Draw one jump more than the item is keyed to. The picture is still a "
            "well-formed run of equal jumps on a well-formed axis -- every §1G invariant "
            "that existed before 2026-09-11 passes it -- but it lands on a different "
            "number than the pupil is graded on, which is the defect a drawn model can "
            "have that a text stem cannot."
        ),
        edits={
            "backend/app/practice_gen/formatters/visual/fmt_number_line.py": (
                '        "jump_count": b,\n',
                '        "jump_count": b + 1,  # planted mutation\n',
            ),
        },
        command=["backend.app.practice_gen.validation.validate_matrix",
                 "--node", "mat_g2_na_q3_1"],
        expected_check="§1G visual payload (the picture agrees with its own answer)",
        expect_output_contains=["visual_payload && landing on"],
        baseline_must_not_contain=["visual_payload"],
    ),
    Mutation(
        name="compare_pair_asks_for_a_sign_and_offers_statements",
        asserts=["pipeline_run"],
        description=(
            "Drop the word-problem wording that asks which STATEMENT is true, leaving the "
            "narrative ending on 'Which sign correctly compares the two amounts?' while "
            "fmt_mcq offers four whole statements -- a stem asking a question its own "
            "options cannot answer. The four-statement presentation (owner ruling "
            "2026-09-11) replaced a permanent 'cannot be determined' fourth option, and "
            "this is the way it can go wrong silently: both halves render, and only the "
            "pupil notices they do not match. The formatter refuses instead."
        ),
        edits={
            "backend/app/practice_gen/dna/na/comparing_ordering.py": (
                                                                         '            result_dict["question_statement"] = (\n                fill("{actor} has {a} {a_word}. {friend} has {b} {b_word}. Which statement is true?", _src=(\'task_type\', \'context\',), actor=S(actor, E(tuple(actors), "the word-problem actors")), a=S(a, "value:a"), a_word=S(a_word, E((singular, plural), "the drawn item pair")), friend=S(friend, E(tuple(friends), "the friends other than the actor")), b=S(b, "value:b"), b_word=S(b_word, E((singular, plural), "the drawn item pair")))\n            )\n',
                                                                         '            pass  # planted mutation: the statement wording removed\n',
                                                                     ),
        },
        command=["backend.app.practice_gen.validation.validate_matrix",
                 "--node", "mat_g1_na_q1_3"],
        expected_check="§1C execution (a formatter refuses a stem its options cannot answer)",
        expect_output_contains=["pipeline_run && question_statement"],
        baseline_must_not_contain=["pipeline_run"],
    ),
    # ── §10's second direction, added with it 2026-09-12 (H-01) ─────────────────────
    #
    # `grader_rejects_correct_answer` above plants an ALWAYS-FALSE grader. Until these
    # existed there was no plant for its mirror: an ALWAYS-TRUE grader satisfied every
    # §10 assertion perfectly, because the only obligation was that a correct answer be
    # accepted. The plan names both explicitly as H-01 closure evidence.
    Mutation(
        name="grader_accepts_wrong_answer",
        asserts=["grading_refusal_10"],
        description=(
            "Make the Lab v1 grader accept every submission -- the exact mirror of "
            "`grader_rejects_correct_answer`, and the defect an accept-only §10 could "
            "never see. A pupil who gets the mathematics wrong is told they are right, "
            "their ELO rises, and mastery is recorded for a competency they do not have."
        ),
        edits={
            "backend/app/routes/matatag_router.py": (
                "    return {\n"
                '        "is_correct": is_correct,\n'
                '        "correct_answer": correct_answer_str,\n'
                '        "trap_triggered": trap_triggered,\n',
                "    return {\n"
                '        "is_correct": True,  # planted mutation: accept every answer\n'
                '        "correct_answer": correct_answer_str,\n'
                '        "trap_triggered": trap_triggered,\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_grade",
                 "--node-ids", "mat_g1_na_q1_0"],
        expected_check="§10 (a known-wrong or malformed submission must be graded incorrect)",
        expect_output_contains=["FAIL grading_refusal_10",
                                "KNOWN-WRONG && told they are right"],
        baseline_must_not_contain=["FAIL grading_refusal_10"],
    ),
    Mutation(
        name="grader_coerces_malformed_boolean",
        asserts=["grading_refusal_10"],
        description=(
            "Restore the lenient true/false membership test that all three graders shared "
            "until 2026-09-12: `str(v).lower() in (\"true\", \"yes\", \"t\", \"1\")`, which has no "
            "failure value, so every unrecognised submission became False. On a "
            "`true_false` item keyed False -- about half of them -- a pupil who submitted "
            "gibberish was graded CORRECT. Measured on three G1 nodes before the fix."
        ),
        edits={
            "backend/app/services/scoring.py": (
                "    student = parse_bool_answer(student_ans)\n"
                "    correct = parse_bool_answer(correct_ans)\n"
                "    return student is not None and correct is not None and student == correct\n",
                "    # planted mutation: the pre-2026-09-12 lenient membership test\n"
                '    student = str(student_ans).strip().lower() in ("true", "yes", "t", "1")\n'
                '    correct = str(correct_ans).strip().lower() in ("true", "yes", "t", "1")\n'
                "    return student == correct\n",
            )
        },
        command=["backend.app.practice_gen.validation.validate_grade",
                 "--node-ids", "mat_g1_na_q1_1"],
        expected_check="§10 (a malformed submission must not be coerced into the keyed answer)",
        expect_output_contains=["FAIL grading_refusal_10", "MALFORMED"],
        baseline_must_not_contain=["FAIL grading_refusal_10"],
    ),
    Mutation(
        name="grader_drops_key_normalisation",
        asserts=["grading_equivalence_10"],
        description=(
            "Drop the `.strip()` from the shared MCQ key normaliser. This was the state "
            "of the tree until 2026-09-12: the comparison was hand-written seven times "
            "and only Lab v2 stripped, so a submission of '  B  ' against a key of 'B' "
            "was refused by the portal and Lab v1 and accepted by Lab v2 -- 211 of 256 "
            "MCQ samples, one submission, two answers."
        ),
        edits={
            "backend/app/services/scoring.py": (
                "    return str(value).strip().upper()\n",
                "    return str(value).upper()  # planted mutation: strip() removed\n",
            )
        },
        command=["backend.app.practice_gen.validation.validate_grade",
                 "--node-ids", "mat_g1_na_q1_0"],
        expected_check="§10 (an equivalent rendering of the correct answer is still accepted)",
        expect_output_contains=["FAIL grading_equivalence_10", "whitespace-"],
        baseline_must_not_contain=["FAIL grading_equivalence_10"],
    ),
    Mutation(
        name="grading_obligation_silently_skipped",
        asserts=["grading_obligation_10"],
        description=(
            "Make generation raise for one node. Until 2026-09-12 §10 answered this with "
            "`except Exception: continue`, so a node whose grading contract was never "
            "exercised at all reported exactly like a node that passed -- the silent-skip "
            "shape AGENTS.md Protocol 3 forbids and plan step 0A names for every "
            "obligation failure."
        ),
        edits={
            "backend/app/services/orchestrator.py": (
                "        rng = random.Random(seed)\n",
                "        rng = random.Random(seed)\n"
                '        if node_id == "mat_g1_na_q1_0":  # planted mutation\n'
                '            raise RuntimeError("planted generation failure")\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_grade",
                 "--node-ids", "mat_g1_na_q1_0"],
        expected_check="§10 (an obligation that cannot be executed fails by name)",
        expect_output_contains=["FAIL grading_obligation_10",
                                "planted generation failure"],
        baseline_must_not_contain=["FAIL grading_obligation_10"],
    ),
    Mutation(
        name="graded_path_reaches_the_network",
        asserts=["grading_hermetic_10"],
        description=(
            "Add an outbound connection to the portal's submit route. This is H-01 in "
            "miniature: §10 used to open the CONFIGURED database, so on 2026-09-12 the "
            "same code crashed Phase 1 in the morning (Neon DNS) and passed in the "
            "afternoon. A gate whose verdict depends on an external host is not a gate "
            "(Protocol 6). The hermetic guard must name the regression, not tolerate it."
        ),
        edits={
            "backend/app/routes/practice_router.py": (
                "    # Grading\n",
                "    # Grading\n"
                "    import socket as _planted_socket  # planted mutation\n"
                '    _planted_socket.create_connection(("example.com", 80), timeout=1)\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_grade",
                 "--node-ids", "mat_g1_na_q1_0"],
        expected_check="§10 (the graded path must not reach the network)",
        expect_output_contains=["FAIL grading_hermetic_10",
                                "outbound network connection"],
        baseline_must_not_contain=["FAIL grading_hermetic_10"],
    ),
    Mutation(
        name="error_detect_wrong_twin_perturbs_an_ungraded_field",
        asserts=["grading_refusal_10"],
        description=(
            "Restore §10's pre-2026-10-21 error-detect perturbation: change `correct_value` "
            "first, even when the item has no error. All three graders score only `has_error` "
            "on a no-error item, so that 'wrong' twin is a CORRECT answer and the gate reports "
            "a grader defect that does not exist -- the 67 false grading_refusal_10 findings "
            "of 2026-10-20 (owner ruling 58: emitter first). mat_g1_na_q1_8 seed 19 is a "
            "no-error item, measured by submission; the fixed emitter flips `has_error` there "
            "and the lc is clean on every validate_slots.paths() path."
        ),
        edits={
            "backend/app/practice_gen/validation/validate_grade.py": (
                '    if answer.get("has_error") is False:\n'
                '        return {**answer, "has_error": True}\n',
                '    if False:  # planted mutation: perturb correct_value first, as before\n'
                '        return {**answer, "has_error": True}\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_grade",
                 "--node-ids", "mat_g1_na_q1_8", "--only", "refuse"],
        expected_check="§10's wrong answer perturbs the field the graders score (ruling 58)",
        expect_output_contains=["FAIL grading_refusal_10",
                                'mat_g1_na_q1_8: seed 19: && "has_error": false'],
        baseline_must_not_contain=["FAIL grading_refusal_10"],
    ),
    Mutation(
        name="grader_rejects_correct_answer_tree_wide",
        asserts=["grading_contract_floor_10"],
        description=(
            "The same always-false Lab v1 grader as `grader_rejects_correct_answer`, run "
            "WITHOUT --node-ids so it lands on the full-tree floor path instead of the "
            "zero-tolerance subset path. `grading_contract_floor_10` was allowlisted as "
            "unproven from 2026-09-08 precisely because both grading mutations were "
            "scoped to one node -- the same gap §9's floor path had already closed on the "
            "render side. It costs a full sweep, which is 33 seconds now that §10 is "
            "hermetic and no longer waits on a database across the public internet. "
            "SCOPED to `--only accept` since 2026-10-21 (owner ruling 58): on "
            "validate_slots.paths() the full tree carries 14 genuine grading_refusal_10 "
            "content findings (Lab v1 on mat_g1_mg_q4_4), so the unscoped command's "
            "baseline exits 1 and the proof would be INVALID. The accept direction this "
            "mutation asserts still runs over all 7,283 graded paths; ~5 min a sweep."
        ),
        edits={
            "backend/app/routes/matatag_router.py": (
                "    return {\n"
                '        "is_correct": is_correct,\n'
                '        "correct_answer": correct_answer_str,\n'
                '        "trap_triggered": trap_triggered,\n',
                "    return {\n"
                '        "is_correct": False,  # planted mutation: reject every answer\n'
                '        "correct_answer": correct_answer_str,\n'
                '        "trap_triggered": trap_triggered,\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_grade", "--only", "accept"],
        expected_check="§10 full-tree floor (mis-gradings measured against GRADE_FLOOR)",
        expect_output_contains=["FAIL grading_contract_floor_10",
                                "mis-gradings exceeds floor"],
        baseline_must_not_contain=["FAIL grading_contract_floor_10"],
    ),
    # ── Runner documentation drift guards ─────────────────────────────────────────
    # Owner rulings 62-63 (2026-10-21): the contract's PROSE names resolve. Both plants land
    # in docs/pgen_contract.md, an INPUT_FILE, so the proofs are Phase-1 admissible. The
    # planted name is split across two string literals ON PURPOSE: this file is under an
    # input root, and a name written here whole would resolve as current code -- the plant
    # would survive while the gate worked (Mandate 2, the second cause).
    Mutation(
        name="contract_names_an_identifier_no_code_ever_held",
        asserts=["contract_prose_identifiers_resolve"],
        description=(
            "Cite, in backticks, a name that no file under the input roots holds and no commit "
            "under backend/ or tests/ ever held -- the shape of the twelve invented names the "
            "2026-10-20 review found in the binding contract while contract_doc_matches_registry "
            "passed. run_all must fail it by name."
        ),
        edits={
            "docs/pgen_contract.md": (
                "BLIND SPOT: this constrains the SHAPE of the id set",
                "BLIND SPOT (planted mutation: proven by `contract_prose_" "planted_never_existed`): "
                "this constrains the SHAPE of the id set",
            )
        },
        command=["pytest", "tests/unit/test_stage_ledger.py::TestDocumentationDriftEndToEnd::"
                 "test_the_live_contract_prose_resolves", "-q", "-p", "no:cacheprovider"],
        expected_check="every backticked contract name exists in code or history (rulings 62-63)",
        expect_output_contains=["test_the_live_contract_prose_resolves",
                                "FAIL contract_prose_identifiers_resolve",
                                "contract_prose_" "planted_never_existed"],
        baseline_must_not_contain=["FAIL contract_prose_identifiers_resolve"],
    ),
    Mutation(
        name="contract_cites_a_commit_git_cannot_resolve",
        asserts=["contract_prose_identifiers_resolve"],
        description=(
            "Cite a commit hash git cannot resolve -- the 2026-10-20 handoff cited commit "
            "28fc7d40, which `git cat-file -t` refuses. The hash branch of the prose gate is a "
            "separate code path from the name branch, so it is proven by its own plant."
        ),
        edits={
            "docs/pgen_contract.md": (
                "BLIND SPOT: this constrains the SHAPE of the id set",
                "BLIND SPOT (planted mutation: landed in `deadbeefcafe1234`): "
                "this constrains the SHAPE of the id set",
            )
        },
        command=["pytest", "tests/unit/test_stage_ledger.py::TestDocumentationDriftEndToEnd::"
                 "test_the_live_contract_prose_resolves", "-q", "-p", "no:cacheprovider"],
        expected_check="every backticked commit hash in the contract resolves (ruling 63)",
        expect_output_contains=["test_the_live_contract_prose_resolves",
                                "FAIL contract_prose_identifiers_resolve",
                                "`deadbeefcafe1234` reads as a commit hash"],
        baseline_must_not_contain=["FAIL contract_prose_identifiers_resolve"],
    ),
    Mutation(
        name="contract_registry_drift_accepted",
        asserts=["contract_doc_matches_registry"],
        description=(
            "Disable the exact contract-table/runner-registry comparison. A binding §-ref "
            "can then disappear from the contract while the runner still reports success."
        ),
        edits={
            "backend/app/practice_gen/validation/run_all.py": (
                "        if doc_refs != registry_refs:\n",
                "        if False:  # planted mutation: contract drift accepted\n",
            )
        },
        command=["pytest", "tests/unit/test_stage_ledger.py::TestDocumentationDriftEndToEnd::test_contract_registry_drift_is_a_named_failure", "-q"],
        expected_check="the binding contract table exactly matches the runner registry",
        expect_output_contains=["test_contract_registry_drift_is_a_named_failure", "failed"],
        baseline_must_not_contain=["test_contract_registry_drift_is_a_named_failure && failed"],
    ),
    Mutation(
        name="failing_unit_suite_accepted",
        asserts=["unit_tests"],
        description=(
            "Replace the unit stage's real verdict with success. The runner must not claim "
            "Phase 1 passed when its own test suite returned a failure."
        ),
        edits={
            "backend/app/practice_gen/validation/run_all.py": (
                "        ok = _run_unit_tests()\n",
                "        ok = True  # planted mutation: failing unit suite accepted\n",
            )
        },
        command=["pytest", "tests/unit/test_stage_ledger.py::TestCrashIsolationEndToEnd::test_a_failing_unit_suite_is_a_named_stage_failure", "-q"],
        expected_check="§0 runner stage (a failing unit suite fails the run)",
        expect_output_contains=["test_a_failing_unit_suite_is_a_named_stage_failure", "failed"],
        baseline_must_not_contain=["test_a_failing_unit_suite_is_a_named_stage_failure && failed"],
    ),
    Mutation(
        name="operator_document_coverage_loss_accepted",
        asserts=["operator_doc_covers_registry"],
        description=(
            "Disable the operator-document coverage floor. The guide can then lose every "
            "registered check while its drift gate still reports success."
        ),
        edits={
            "backend/app/practice_gen/validation/run_all.py": (
                "        if len(named) < floor:\n",
                "        if False:  # planted mutation: stale operator guide accepted\n",
            )
        },
        command=["pytest", "tests/unit/test_stage_ledger.py::TestDocumentationDriftEndToEnd::test_operator_document_coverage_loss_is_a_named_failure", "-q"],
        expected_check="the operator guide retains its registered-check coverage floor",
        expect_output_contains=["test_operator_document_coverage_loss_is_a_named_failure", "failed"],
        baseline_must_not_contain=["test_operator_document_coverage_loss_is_a_named_failure && failed"],
    ),
    Mutation(
        name="missing_operator_document_accepted",
        asserts=["operator_doc_covers_registry"],
        description=(
            "Substitute an in-memory list of all refs when testing_pipeline.md is absent. "
            "The former exists-guard behaved equivalently: deletion silently skipped the gate."
        ),
        edits={
            "backend/app/practice_gen/validation/run_all.py": (
                "        text = _OPERATOR_DOC_PATH.read_text(encoding=\"utf-8\")\n",
                "        text = (_OPERATOR_DOC_PATH.read_text(encoding=\"utf-8\") if "
                "_OPERATOR_DOC_PATH.exists() else \"\\n\".join(registry_refs))  # planted mutation\n",
            )
        },
        command=["pytest", "tests/unit/test_stage_ledger.py::TestDocumentationDriftEndToEnd::test_missing_operator_document_is_a_named_failure", "-q"],
        expected_check="an absent operator guide is a named failure, never a skipped check",
        expect_output_contains=["test_missing_operator_document_is_a_named_failure", "failed"],
        baseline_must_not_contain=["test_missing_operator_document_is_a_named_failure && failed"],
    ),
    # ── The stage ledger (H-03, 2026-09-12) ────────────────────────────────────────
    #
    # These drive pytest rather than a validator, for the reason `subtraction_pool_uncapped`
    # already does: the behaviour lives in `run_all` itself, a full Phase 1 run costs about
    # eight minutes, and the Phase 2 band's baseline is red by construction so a plant there
    # could not be scored at all (Mandate 2). `tests/unit/test_stage_ledger.py` drives the
    # REAL StageLedger and the REAL run_all with every validator stubbed, so the plant lands
    # on the production control flow and is caught by name in under a second.
    #
    # NAMED LIMIT: because the catcher is a unit test rather than a live `run_all`, these
    # prove the ledger's control flow, not that a crash in a REAL validator is contained.
    # The measurement that establishes the latter is recorded in the test module's docstring
    # and in HARDENING_EVIDENCE.md, and was taken by monkeypatching a live run.
    Mutation(
        name="stage_crash_escapes_the_ledger",
        asserts=["stage_crashed_"],
        description=(
            "Let a stage's exception propagate instead of being recorded. This is exactly "
            "the state of run_all until 2026-09-12, and it was measured: one stage raising "
            "took §10, §8, §7, the two-direction tripwire AND the final summary with it, "
            "and printed nothing naming what had been lost. An operator saw a traceback, "
            "not the fact that the grading contract never ran."
        ),
        edits={
            "backend/app/practice_gen/validation/run_all.py": (
                "        except BaseException as exc:  # noqa: BLE001 - a crash must not escape a stage\n",
                "        except () as exc:  # planted mutation: the boundary catches nothing\n",
            )
        },
        command=["pytest", "tests/unit/test_stage_ledger.py", "-q", "-p", "no:cacheprovider"],
        expected_check="the stage exception boundary (a crash is a named failure, not an escape)",
        expect_output_contains=["test_a_raising_stage_is_contained_and_named"],
        baseline_must_not_contain=["test_a_raising_stage_is_contained_and_named"],
    ),
    Mutation(
        name="unreached_stage_reported_as_clean",
        asserts=["stage_ledger_complete"],
        description=(
            "Stop counting a scheduled-but-never-entered stage as a failure. A fail-fast "
            "abort then reports exactly like a clean run of a smaller suite: the stages it "
            "never reached simply vanish from the report. An obligation nobody checked is "
            "not an obligation that passed -- that is the whole claim of this ledger, and "
            "without this plant nothing proves the harness makes it."
        ),
        edits={
            "backend/app/practice_gen/validation/run_all.py": (
                '        elif stage.state in ("scheduled", "attempted"):\n',
                '        elif stage.state in ():  # planted mutation: unreached == fine\n',
            )
        },
        command=["pytest", "tests/unit/test_stage_ledger.py", "-q", "-p", "no:cacheprovider"],
        expected_check="the stage ledger (an unreached obligation is a failure, not silence)",
        expect_output_contains=["test_a_stage_that_never_ran_is_a_ledger_failure"],
        baseline_must_not_contain=["test_a_stage_that_never_ran_is_a_ledger_failure"],
    ),
    Mutation(
        name="crash_deletes_its_own_expected_refs",
        asserts=["two_direction_contract_match"],
        description=(
            "Let a CRASHED stage discard its own §-refs from the two-direction comparison, "
            "the way a FAILED stage legitimately does. The tripwire that exists to notice a "
            "registered check never executing is then silenced by the very crash that "
            "stopped it executing. This also PAYS an allowlist entry: "
            "`two_direction_contract_match` had been unproven since 2026-09-08."
        ),
        edits={
            "backend/app/practice_gen/validation/run_all.py": (
                '            if _stage.state == "failed":\n',
                '            if _stage.state in ("failed", "crashed"):  # planted mutation\n',
            )
        },
        command=["pytest", "tests/unit/test_stage_ledger.py", "-q", "-p", "no:cacheprovider"],
        expected_check="two-direction drift (a crash cannot delete its own expected refs)",
        expect_output_contains=["test_a_crash_cannot_delete_its_own_expected_refs"],
        baseline_must_not_contain=["test_a_crash_cannot_delete_its_own_expected_refs"],
    ),
    Mutation(
        name="failed_stage_left_out_of_the_verdict",
        asserts=["stage_failure_reaches_verdict"],
        description=(
            "Stop reading failed stages from the ledger when computing run_all's verdict, "
            "which restores the hole measured on 2026-10-09: the late stages reached the "
            "verdict through one flag per stage name, dangling_reference_1M had no "
            "branch, and run_all(phase=1) returned 0 with §1M failing. The test fails each "
            "scheduled stage in turn, read from run_all's own schedule, and must name the "
            "stages whose failure no longer reaches the exit code."
        ),
        edits={
            # RE-ANCHORED 2026-10-09 (H2): the verdict is no longer one boolean over the
            # ledger's failed stages but a classification of the labels each stage
            # reported. A stage that fails WITHOUT a label (the test's stub: `lambda:
            # False`) reaches the verdict only through this line, as integrity.
            "backend/app/practice_gen/validation/run_all.py": (
                '        if stage.state == "failed" and not stage.labels:\n',
                '        if False:  # planted mutation: a label-less failure reaches no verdict\n',
            )
        },
        command=["pytest", "tests/unit/test_stage_ledger.py", "-q", "-p", "no:cacheprovider",
                 "-k", "TestStageFailureReachesVerdict"],
        expected_check="run_all verdict (every failed stage fails the run)",
        expect_output_contains=["stage_failure_reaches_verdict: these stages",
                                "dangling_reference_1M"],
        baseline_must_not_contain=["stage_failure_reaches_verdict: these stages"],
    ),
    Mutation(
        name="stage_runs_in_the_wrong_band",
        asserts=["stage_phase_matches_manifest"],
        description=(
            "Stop comparing each stage's declared refs against the band "
            "`_manifest.CHECK_PHASE` registers them to. These are two registries "
            "describing one fact and nothing compared them until 2026-09-12: move §9 to "
            "Phase 2 in the manifest and `render_contract_9` still runs in Phase 1, so "
            "`--phase 2` reports it registered-but-never-executed forever while "
            "`--phase 1` goes on executing a ref it does not own. The wrong-phase path "
            "plan step 0A asks to be proved."
        ),
        edits={
            "backend/app/practice_gen/validation/run_all.py": (
                "            elif registered != stage.phase:\n",
                "            elif False:  # planted mutation: bands need not agree\n",
            )
        },
        command=["pytest", "tests/unit/test_stage_ledger.py", "-q", "-p", "no:cacheprovider"],
        expected_check="the stage schedule agrees with _manifest.CHECK_PHASE on every ref",
        expect_output_contains=["test_a_ref_registered_to_the_other_band_is_caught"],
        baseline_must_not_contain=["test_a_ref_registered_to_the_other_band_is_caught"],
    ),
    # ── The exit-code split (owner ruling 27, batch H2, 2026-10-09) ──────────────────
    # run_all exits 1 on integrity, else 2 on content, else 0, classifying every finding
    # by the label that reported it. Each plant below lands on the ONE line of
    # `_classify_verdict` / `_print_verdict` / `_manifest.FINDING_CLASS` that carries its
    # property, and tests/unit/test_verdict.py drives the real run_all with every
    # validator stubbed, iterating FINDING_CLASS itself, so it is caught by name in
    # seconds. NAMED LIMIT: as for the ledger mutations above, these prove the verdict's
    # control flow, not that each real validator prints the right label.
    Mutation(
        name="verdict_content_leaks_into_integrity",
        asserts=["verdict_content_exits_2"],
        description=(
            "Classify CONTENT findings as integrity. run_all then exits 1 on the generator "
            "work queue, which is exactly the state before H2 -- a check could not be "
            "proven while content debt sat in its baseline, and harness work could not "
            "finish while generator work remained (owner rulings 23 and 27)."
        ),
        edits={
            "backend/app/practice_gen/validation/run_all.py": (
                "            elif cls == INTEGRITY:\n",
                "            elif cls in (INTEGRITY, CONTENT):  # planted mutation: content is integrity\n",
            )
        },
        command=["pytest", "tests/unit/test_verdict.py", "-q", "-p", "no:cacheprovider",
                 "-k", "test_verdict_content_exits_2"],
        expected_check="run_all verdict (content findings alone exit 2)",
        expect_output_contains=["verdict_content_exits_2: these CONTENT labels"],
        baseline_must_not_contain=["verdict_content_exits_2: these CONTENT labels"],
    ),
    Mutation(
        name="verdict_integrity_hidden_by_content",
        asserts=["verdict_integrity_exits_1"],
        description=(
            "Let content findings mask an integrity failure: exit 2 whenever any content "
            "finding exists, even beside a failed mutation proof or a stale artifact. "
            "Harness work is done at exit 0 OR 2, so this certifies a broken harness on "
            "every tree that still has generator work -- every tree, for the foreseeable "
            "future."
        ),
        edits={
            "backend/app/practice_gen/validation/run_all.py": (
                "    if integrity:\n        print(f\"{scope}: INTEGRITY FAILURE",
                "    if integrity and not content:  # planted mutation: content hides integrity\n"
                "        print(f\"{scope}: INTEGRITY FAILURE",
            )
        },
        command=["pytest", "tests/unit/test_verdict.py", "-q", "-p", "no:cacheprovider",
                 "-k", "test_verdict_integrity_exits_1"],
        expected_check="run_all verdict (an integrity finding exits 1 whatever the content)",
        expect_output_contains=["verdict_integrity_exits_1: these INTEGRITY labels"],
        baseline_must_not_contain=["verdict_integrity_exits_1: these INTEGRITY labels"],
    ),
    Mutation(
        name="unclassified_label_read_as_content",
        asserts=["finding_label_unclassified"],
        description=(
            "Let a label FINDING_CLASS does not name fall through to content. A new check "
            "-- or a misspelt label on an old one -- then reaches exit 2 without anyone "
            "having decided what kind of finding it reports, which is how an allowlist "
            "drifts silently."
        ),
        edits={
            "backend/app/practice_gen/validation/run_all.py": (
                "            if cls is None:\n                integrity.append(\n",
                "            if cls is None and False:  # planted mutation: unclassified is content\n"
                "                integrity.append(\n",
            )
        },
        command=["pytest", "tests/unit/test_verdict.py", "-q", "-p", "no:cacheprovider"],
        expected_check="run_all verdict (an unclassified label is integrity)",
        expect_output_contains=["test_an_unclassified_printed_label_is_integrity"],
        baseline_must_not_contain=["test_an_unclassified_printed_label_is_integrity"],
    ),
    Mutation(
        name="finding_class_row_removed",
        asserts=["finding_class_registry_complete"],
        description=(
            "Delete one label's row from FINDING_CLASS. The label is still emitted, so the "
            "registry no longer covers the inventory -- the direction that would let a "
            "check reach the verdict only on the day it first fails."
        ),
        edits={
            "backend/app/practice_gen/validation/_manifest.py": (
                '    "attester_packet_refused_2L": CONTENT,\n',
                '    # planted mutation: attester_packet_refused_2L row removed\n',
            )
        },
        command=["pytest", "tests/unit/test_verdict.py", "-q", "-p", "no:cacheprovider",
                 "-k", "test_finding_class_registry_complete"],
        expected_check="FINDING_CLASS covers every emitted label",
        expect_output_contains=["finding_class_registry_complete: FINDING_CLASS and the §8",
                                "attester_packet_refused_2L"],
        baseline_must_not_contain=["finding_class_registry_complete: FINDING_CLASS and the §8"],
    ),
    Mutation(
        name="finding_class_phantom_row",
        asserts=["finding_class_registry_complete"],
        description=(
            "Classify a label nothing emits. The row reads as a decided classification "
            "while covering nothing, and would silently classify any future check that "
            "reused the name -- the other direction of the registry's completeness."
        ),
        edits={
            "backend/app/practice_gen/validation/_manifest.py": (
                '    "worker_crash": INTEGRITY,                   # the matrix pool lost a node: harness crash\n',
                '    "worker_crash": INTEGRITY,                   # the matrix pool lost a node: harness crash\n'
                '    "no_check_emits_this": CONTENT,  # planted mutation: phantom row\n',
            )
        },
        command=["pytest", "tests/unit/test_verdict.py", "-q", "-p", "no:cacheprovider",
                 "-k", "test_finding_class_registry_complete"],
        expected_check="FINDING_CLASS names nothing the harness cannot emit",
        expect_output_contains=["finding_class_registry_complete: FINDING_CLASS and the §8",
                                "no_check_emits_this"],
        baseline_must_not_contain=["finding_class_registry_complete: FINDING_CLASS and the §8"],
    ),
    # ── §14 structured slots (owner rulings 28, 33, 34; batch H3, 2026-10-10) ───────────
    # Every plant lands on mat_g2_na_q3_8 (division / true_false), instrumented end to end
    # in H3 with a clean §14 baseline (0 findings at 20 seeds), through the module CLI's lc
    # scope -- the same `render_findings` run_all's stage calls over every lc.
    Mutation(
        name="slot_value_escapes_its_range",
        asserts=["slot_domain_escape_14"],
        description=(
            "Widen the draw past the range the generator declares for the slot. A judge "
            "approves a stem together with the domain of every slot (ruling 24); a value "
            "outside it is content nobody approved, which is the escape §14 exists to catch."
        ),
        edits={
            "backend/app/practice_gen/dna/na/division.py": (
                "        n = rng.randint(1, n_max)\n",
                "        n = rng.randint(n_max + 1, n_max + 50)  # planted mutation: the draw escapes its range\n",
            )
        },
        command=["backend.app.practice_gen.validation.validate_slots", "--node-ids", "mat_g2_na_q3_8"],
        expected_check="§14 domain (a slot value outside its declared range)",
        expect_output_contains=["slot_domain_escape_14 (", "is outside its declared range"],
        baseline_must_not_contain=["FAIL slot_domain_escape_14"],
    ),
    Mutation(
        name="slot_recorded_without_domain",
        asserts=["slot_unclassified_14"],
        description=(
            "Record a slot as a bare value with no domain. The text is unchanged, so every "
            "other gate stays green; only the classification is gone, and a slot with no "
            "domain is one no judge can approve and no check can bound."
        ),
        edits={
            "backend/app/practice_gen/dna/na/division.py": (
                                                               '            fill("Divide {n} by 2: how many 2s fit into {n}?", _src=(\'task_type\',), n=n_slot),\n',
                                                               '            fill("Divide {n} by 2: how many 2s fit into {n}?", _src=(\'task_type\',), n=n),  # planted mutation\n',
                                                           )
        },
        command=["backend.app.practice_gen.validation.validate_slots", "--node-ids", "mat_g2_na_q3_8"],
        expected_check="§14 classification (every slot names a domain)",
        expect_output_contains=["slot_unclassified_14 (", "recorded with no domain"],
        baseline_must_not_contain=["FAIL slot_unclassified_14"],
    ),
    Mutation(
        name="formatter_text_bypasses_slots",
        asserts=["slot_text_unaccounted_14"],
        description=(
            "Build the true/false stem with a plain f-string again. The rendered text is "
            "BYTE-IDENTICAL -- only the record is missing -- so this proves accounting works "
            "by the generator's record, never by the text looking right (ruling 28)."
        ),
        edits={
            "backend/app/practice_gen/formatters/textual/fmt_true_false.py": (
                '        question_text=fill("{statement}. True or False?",\n'
                '                           statement=S(transform("strip_trailing_period", statement), "fill")),\n',
                "        question_text=f\"{transform('strip_trailing_period', statement)}. True or False?\",  # planted mutation\n",
            )
        },
        command=["backend.app.practice_gen.validation.validate_slots", "--node-ids", "mat_g2_na_q3_8"],
        expected_check="§14 accounting (every learner-read field is a recorded fill)",
        expect_output_contains=["slot_text_unaccounted_14 (", "question_text"],
        baseline_must_not_contain=["FAIL slot_text_unaccounted_14"],
    ),
    Mutation(
        name="slot_transform_misrecorded",
        asserts=["slot_template_mismatch_14"],
        description=(
            "Let a transformation record text its own replay does not reproduce. A record "
            "that disagrees with its template is not evidence of what produced the text, and "
            "a judge's approval of that template would then cover something else."
        ),
        edits={
            "backend/app/practice_gen/slots.py": (
                "    out = TRANSFORMS[name](text, **extra)\n",
                "    out = TRANSFORMS[name](text, **extra) + \" \"  # planted mutation: record disagrees with replay\n",
            )
        },
        command=["backend.app.practice_gen.validation.validate_slots", "--node-ids", "mat_g2_na_q3_8"],
        expected_check="§14 replay (a recorded fill reproduces from its template and slots)",
        expect_output_contains=["slot_template_mismatch_14 (", "replay gives"],
        baseline_must_not_contain=["FAIL slot_template_mismatch_14"],
    ),
    Mutation(
        name="slot_domain_id_unresolvable",
        asserts=["slot_domain_unknown_14"],
        description=(
            "Misspell a domain id. The harness can then not judge the slot at all -- the one "
            "§14 failure classed INTEGRITY, because it is the check that is broken, not the "
            "content."
        ),
        edits={
            "backend/app/practice_gen/dna/na/division.py": (
                '        n_slot = S(n, "value:dividend")\n',
                '        n_slot = S(n, "vallue:dividend")  # planted mutation\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_slots", "--node-ids", "mat_g2_na_q3_8"],
        expected_check="§14 domain resolution (every domain id resolves)",
        expect_output_contains=["slot_domain_unknown_14 (", "vallue:dividend"],
        baseline_must_not_contain=["FAIL slot_domain_unknown_14"],
    ),
    Mutation(
        name="statement_bypasses_slots_behind_a_transform",
        asserts=["slot_text_unaccounted_14"],
        description=(
            "Build one even/odd statement with a plain f-string again. fmt_true_false wraps "
            "every statement in `transform('strip_trailing_period', ...)`, which records "
            "'{text}' around its input; when the strip is the identity the output equals the "
            "input, and until H5 that let an un-instrumented statement account for ITSELF "
            "(46 families on 2026-10-10). §14 must require another fill to produce it."
        ),
        edits={
            "backend/app/practice_gen/formatters/textual/fmt_true_false.py": (
                                                                                 '                    fill("{d} ÷ 2 comes out exactly, so {d} is an even number", _src=(\'task_type\',), d=d_slot),\n',
                                                                                 '                    f"{dividend} ÷ 2 comes out exactly, so {dividend} is an even number",  # planted mutation\n',
                                                                             )
        },
        command=["backend.app.practice_gen.validation.validate_slots", "--node-ids", "mat_g2_na_q3_8"],
        expected_check="§14 accounting (a nested statement must be another recorded fill's text)",
        expect_output_contains=["slot_text_unaccounted_14 (", "fmt_true_false.py"],
        baseline_must_not_contain=["FAIL slot_text_unaccounted_14"],
    ),
    # ── §14 (e) type-only slots (owner rulings 42-43; batch H4-0, 2026-10-12) ─────────────
    # mat_g2_na_q3_8 reaches no type-only slot without a reason since H4-0 (its even/odd hint's
    # remainder became E((0, 1)); its half and double carry the registered `arithmetic` reason
    # with src=("dividend",)). One plant per path of `type_only_reason`: no reason at all, a
    # kind the registry does not hold, and a src the generator does not carry.
    Mutation(
        name="slot_loosened_to_type_only",
        asserts=["slot_domain_type_only_14"],
        description=(
            "Loosen the even/odd hint's remainder from E((0, 1)) back to a type-only "
            "`derived(left)`. The text is unchanged and every other gate stays green, but a "
            "judge approving that slot would bound nothing the learner reads (ruling 42)."
        ),
        edits={
            "backend/app/practice_gen/dna/na/division.py": (
                '                 n=n_slot, left=S(left, E((0, 1), "the remainder of the dividend divided by 2"))),\n',
                '                 n=n_slot, left=derived(left)),  # planted mutation: loosened to type-only\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_slots", "--node-ids", "mat_g2_na_q3_8"],
        expected_check="§14 (e) a type-only slot carries a named reason (ruling 42)",
        expect_output_contains=["slot_domain_type_only_14 (", "slot 'left'", "bounds the type, not the value"],
        baseline_must_not_contain=["FAIL slot_domain_type_only_14"],
    ),
    Mutation(
        name="type_only_reason_unregistered",
        asserts=["slot_domain_type_only_14"],
        description=(
            "Give the hint's half a reason kind the registry does not hold. A reason is "
            "named only if slots.DERIVED_REASONS defines it (ruling 43); an unregistered "
            "word would let any slot excuse itself with text nobody defined."
        ),
        edits={
            "backend/app/practice_gen/dna/na/division.py": (
                '                 half=derived(half, src=("dividend",), why="arithmetic"),\n',
                '                 half=derived(half, src=("dividend",), why="arithmetics"),  # planted mutation\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_slots", "--node-ids", "mat_g2_na_q3_8"],
        expected_check="§14 (e) a reason is a registered DERIVED_REASONS kind (ruling 43)",
        expect_output_contains=["slot_domain_type_only_14 (", "slot 'half'", "'arithmetics' is not a registered"],
        baseline_must_not_contain=["FAIL slot_domain_type_only_14"],
    ),
    Mutation(
        name="type_only_reason_cites_absent_src",
        asserts=["slot_domain_type_only_14"],
        description=(
            "Let the hint's double cite a src key the generator's values do not carry. "
            "Ruling 43 anchors every reason to generated values the judge can see the "
            "domains of; a src naming nothing real anchors the slot to nothing."
        ),
        edits={
            "backend/app/practice_gen/dna/na/division.py": (
                '                 twice=derived(2 * half, src=("dividend",), why="arithmetic"),\n',
                '                 twice=derived(2 * half, src=("dividend_halved",), why="arithmetic"),  # planted mutation\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_slots", "--node-ids", "mat_g2_na_q3_8"],
        expected_check="§14 (e) a reason's src names keys the generator carries (ruling 43)",
        expect_output_contains=["slot_domain_type_only_14 (", "slot 'twice'", "do not carry"],
        baseline_must_not_contain=["FAIL slot_domain_type_only_14"],
    ),
    # ── §15 composition (H5, owner rulings 35-36). Both plants rewrap the counting stem the
    # way number_line_read and emoji_pictorial do on mat_g1_na_q2_1 today, scoped to the mcq
    # renders of that lc, whose baseline is clean, so the planted rewrap is the only cause.
    Mutation(
        name="selector_value_dropped_by_formatter",
        asserts=["selector_value_unexhibited_15"],
        description=(
            "Let the mcq formatter ask 'What number comes next when counting?' without the "
            "sequence. The selector still matches skip_by, the hints still describe the count, "
            "and nothing the learner reads outside the hints exhibits the step -- the "
            "mat_g1_na_q2_1 number-line instance, planted where the record can decide it."
        ),
        edits={
            "backend/app/practice_gen/formatters/textual/fmt_mcq.py": (
                '            return fill("What number comes next when counting: {seq}, ___?", seq=SEQ)\n',
                '            return fill("What number comes next when counting?")  # planted mutation\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_composition",
                 "--node-ids", "mat_g1_na_q2_1", "--formatters", "mcq"],
        expected_check="§15 record (a selected value reaches non-hint learner-read text)",
        expect_output_contains=["FAIL selector_value_unexhibited_15 (", "skip_by"],
        baseline_must_not_contain=["FAIL selector_value_unexhibited_15"],
    ),
    Mutation(
        name="derived_value_dropped_by_formatter",
        asserts=["selector_value_unexhibited_15"],
        description=(
            "Owner ruling 41: §15 credits a selector through a SHOWN value the generator "
            "declared it chose because of that selector (addition's zero_identity: the 0 "
            "operand derives from task_type). Let fmt_mcq drop operand `a` from the stem while "
            "the declaration stays. On the renders where the 0 is `a`, the learner no longer "
            "sees what the selector chose, so §15 must report it rather than credit task_type "
            "through a value that is not on the page (mat_g1_na_q1_8, clean baseline)."
        ),
        edits={
            "backend/app/practice_gen/formatters/textual/fmt_mcq.py": (
                '            return fill("What is {a} + {b}?", a=S(a, "value:a"), b=S(b, "value:b"))\n',
                '            return fill("What is the sum with {b}?", b=S(b, "value:b"))  # planted mutation\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_composition",
                 "--node-ids", "mat_g1_na_q1_8", "--formatters", "mcq"],
        expected_check="§15 record (a shown value's declared derivation is credited only while it is shown)",
        expect_output_contains=["FAIL selector_value_unexhibited_15 (", "mat_g1_na_q1_8"],
        baseline_must_not_contain=["FAIL selector_value_unexhibited_15"],
    ),
    Mutation(
        name="hint_quotes_unshown_sequence",
        asserts=["hint_sequence_unshown_15"],
        description=(
            "Let the mcq stem show the sequence without its first term while the hint still "
            "quotes all four ('Look at the list of numbers: 72, 74, 76, 78'). The record "
            "still claims the stem derives from skip_by, so only the text stopgap can see that "
            "the hint describes numbers the item does not show."
        ),
        edits={
            "backend/app/practice_gen/formatters/textual/fmt_mcq.py": (
                '        seq_str = join(", ", [S(x, E(tuple(seq), "values[\'sequence\']")) for x in seq])\n        # Structured slots (H5, owner rulings 28 and 35): the sequence exhibits the step.\n',
                '        seq_str = join(", ", [S(x, E(tuple(seq), "values[\'sequence\']")) for x in seq[1:]])  # planted mutation\n        # Structured slots (H5, owner rulings 28 and 35): the sequence exhibits the step.\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_composition",
                 "--node-ids", "mat_g1_na_q2_1", "--formatters", "mcq"],
        expected_check="§15 stopgap (a hint quotes a run the item does not show)",
        expect_output_contains=["FAIL hint_sequence_unshown_15 (", "Look at the list of numbers"],
        baseline_must_not_contain=["FAIL hint_sequence_unshown_15"],
    ),
    # ── §12's renderer-registration dispositions (H-08, 2026-09-18) ────────────────
    #
    # An unreachable registration is not itself a defect; an UNEXPLAINED one is. "The suite
    # covers 15 of 20" reads identically whether the other five are retired names or live
    # components nothing renders -- and measurement showed it was BOTH: three dead routes
    # and two live on the intro surface, after the docstring had called all five legacy/dead
    # since 2026-09-14. Added while the finding count was zero (Mandate 5).
    Mutation(
        name="unreachable_registration_without_a_disposition",
        asserts=["renderer_registration_disposition_12"],
        description=(
            "Rename a disposition key so a registration the practice obligation graph "
            "cannot reach carries no explanation. This is the state §12 was in until "
            "2026-09-18: five registrations reported NOT COVERED with nothing recording "
            "why, so a component that had been retired and a component that is live on "
            "another student-facing surface were indistinguishable in the artifact. The "
            "plant fires both directions of the gate at once -- Categorize becomes "
            "undispositioned, and the renamed key becomes stale bookkeeping."
        ),
        edits={
            "backend/app/practice_gen/validation/validate_render.py": (
                '    "Categorize": (\n',
                '    "planted_mutation_not_a_registration": (  # planted mutation\n',
            ),
        },
        command=["backend.app.practice_gen.validation.validate_render", "--artifact-only"],
        expected_check="§12 (every unreachable renderer registration carries a disposition)",
        expect_output_contains=["'Categorize' && NO disposition"],
        baseline_must_not_contain=["NO disposition"],
    ),
    # ── The Phase-1-wide network guard (2026-09-16) ────────────────────────────────
    #
    # Same shape and same reason as the stage-ledger block above: the live catcher would
    # be `run_all --phase 1`, whose baseline is RED today on `assertion_coverage_8`, and a
    # plant scored against a red baseline is rejected rather than proven (Mandate 2).
    # `tests/unit/test_phase1_hermetic.py` drives the REAL StageLedger, so the plant lands
    # on the production control flow.
    #
    # NAMED LIMIT: this proves the guard's PLACEMENT in the runner, not that a real
    # validator's outbound connection is caught, and the guard patches this interpreter
    # only -- subprocess and multiprocessing children are outside it. Both limits are in
    # the test module's docstring, StageLedger.run's docstring and docs/pgen_contract.md.
    Mutation(
        name="phase1_stage_escapes_the_network_guard",
        asserts=["phase1_hermetic"],
        description=(
            "Run Phase 1 stage bodies outside the socket guard. This is exactly the state "
            "of the harness until 2026-09-16: `hermetic_database()` was called in ONE "
            "place, `validate_grade`, so §10 was hermetic and the other thirteen Phase 1 "
            "stages could reach any host without a single assertion noticing. The failure "
            "that shape produces was measured on 2026-09-12 under H-01 -- the same tree "
            "crashed on Neon DNS in the morning and passed in the afternoon -- so the "
            "cost of leaving it unguarded is a gate whose verdict depends on the weather "
            "on the public internet (Protocol 6)."
        ),
        edits={
            "backend/app/practice_gen/validation/run_all.py": (
                "            with (no_network() if stage.phase == 1 else nullcontext()), redirect_stdout(tee):\n",
                "            with nullcontext(), redirect_stdout(tee):  # planted mutation: Phase 1 is unguarded\n",
            )
        },
        command=["pytest", "tests/unit/test_phase1_hermetic.py", "-q", "-p", "no:cacheprovider"],
        expected_check="the Phase 1 network guard (an outbound connection is named, not silent)",
        expect_output_contains=["test_a_phase1_stage_reaching_the_network_is_named"],
        baseline_must_not_contain=["test_a_phase1_stage_reaching_the_network_is_named"],
    ),
    # ── §11, the obligation manifest (H-04, 2026-09-12) ────────────────────────────
    Mutation(
        name="obligation_derivations_diverge",
        asserts=["obligation_derivations_agree"],
        description=(
            "Drop one production gate from the node-first traversal only, so the two "
            "derivations stop describing the same reachable space. This is the failure "
            "the plan's own recorded figure walked into: 4,325 obligations across 463 "
            "pairs, derived once, by a probe that is no longer on disk, reproducible by "
            "no candidate model. A count nobody can re-derive is a number, not evidence."
        ),
        edits={
            "tests/obligation_manifest.py": (
                "                if formatter_refused_at_node(dna, comp_bounds, formatter, node_id):\n"
                "                    rejections.append(Rejection(\n",
                "                if False:  # planted mutation: one gate, one traversal\n"
                "                    rejections.append(Rejection(\n",
            )
        },
        # --integrity-only since 2026-10-17: the five unreachable routes are content findings
        # now (ruling 53) and would make this integrity proof's baseline red (Mandate 5).
        command=["backend.app.practice_gen.validation.validate_obligations", "--only", "manifest", "--integrity-only"],
        expected_check="§11 (two independent derivations of the reachable count agree)",
        expect_output_contains=["FAIL obligation_derivations_agree",
                                "disagree"],
        baseline_must_not_contain=["FAIL obligation_derivations_agree"],
    ),
    Mutation(
        name="dead_formatter_route_ignored",
        asserts=["obligation_routes_reachable"],
        description=(
            "Take calendar_read away from the only DNA that declares it, so the route stays "
            "registered in adapter.FORMATTER_ROUTES while no obligation can reach it. §2B/§2C "
            "hold 'what a node ADVERTISES must be servable'; this holds the reverse for routes. "
            "Until 2026-10-17 the five standing dead routes sat under a shrink-only floor; owner "
            "ruling 53 made each a named content finding, so the proof is scoped with --routes "
            "to a route that is reachable at baseline (Mandate 5). The first version planted a "
            "brand-new route, which a --routes scope cannot name at baseline."
        ),
        edits={
            "backend/app/practice_gen/compatibility.py": (
                '    "calendar": [\n        "calendar_read",\n',
                '    "calendar": [  # planted mutation: calendar_read undeclared\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_obligations", "--only", "manifest",
                 "--routes", "calendar_read"],
        expected_check="§11 (a registered formatter route no obligation can reach; ruling 53)",
        expect_output_contains=["FAIL obligation_routes_reachable",
                                "route 'calendar_read'"],
        baseline_must_not_contain=["FAIL obligation_routes_reachable"],
    ),
    Mutation(
        name="obligation_interest_dimension_dropped",
        asserts=["obligation_dimension_coverage_11"],
        description=(
            "Drop the automatic-interest request from the finite Cartesian product. "
            "The executor would become smaller and faster while silently ceasing to "
            "exercise the production path used when a learner has no stored preference."
        ),
        edits={
            "tests/obligation_executor.py": (
                "    return (None, *sorted(bank))\n",
                "    return tuple(sorted(bank))  # planted mutation: automatic path dropped\n",
            )
        },
        # --integrity-only since 2026-10-17: the five unreachable routes are content findings
        # now (ruling 53) and would make this integrity proof's baseline red (Mandate 5).
        command=["backend.app.practice_gen.validation.validate_obligations", "--only", "manifest", "--integrity-only"],
        expected_check="§11 (every finite serving dimension is crossed)",
        expect_output_contains=["FAIL obligation_dimension_coverage_11",
                                "fewer than 27 interest request paths"],
        baseline_must_not_contain=["FAIL obligation_dimension_coverage_11"],
    ),
    Mutation(
        name="declared_obligation_refused_at_execution",
        asserts=["obligation_execution_11"],
        description=(
            "Make the production orchestrator refuse one node that the manifest declares "
            "reachable. Enumeration still succeeds; only executing the fixed student-path "
            "sentinel proves the counted obligation can actually be served."
        ),
        edits={
            "backend/app/services/orchestrator.py": (
                "    ) -> FormattedProblem:\n"
                "        if seed is None:\n",
                "    ) -> FormattedProblem:\n"
                "        if node_id == 'mat_g1_dp_q3_0':\n"
                "            raise ValueError(f'planted obligation refusal seed={seed}')\n"
                "        if seed is None:\n",
            )
        },
        command=["backend.app.practice_gen.validation.validate_obligations", "--only", "sentinels"],
        expected_check="§11 (every declared-reachable PR sentinel executes)",
        expect_output_contains=["FAIL obligation_execution_11",
                                "planted obligation refusal",
                                "seed="],
        baseline_must_not_contain=["FAIL obligation_execution_11"],
    ),
    Mutation(
        name="obligation_benchmark_outlives_source",
        asserts=["obligation_benchmark_11"],
        description=(
            "Change executor source without re-running the 1,000-cache-key benchmark. "
            "A performance and reachability projection about different bytes is stale "
            "evidence, even when its recorded run had zero failures."
        ),
        edits={
            "tests/obligation_executor.py": (
                "TARGET_RELEASE_SECONDS = 4 * 60 * 60\n",
                "TARGET_RELEASE_SECONDS = 4 * 60 * 60 + 1  # planted source drift\n",
            )
        },
        command=["backend.app.practice_gen.validation.validate_obligations", "--only", "benchmark"],
        expected_check="§11 (the benchmark is bound to current executor/source bytes)",
        expect_output_contains=["FAIL obligation_benchmark_11",
                                "source/input digest is stale"],
        baseline_must_not_contain=["FAIL obligation_benchmark_11"],
    ),
    Mutation(
        name="obligation_executor_continues_after_failure",
        asserts=["obligation_execution_11"],
        description=(
            "Continue executing cache keys after the first named failure. This wastes the "
            "rest of a release shard after its all-or-nothing receipt is already impossible "
            "and can hide the failure behind hours of unnecessary work."
        ),
        edits={
            "tests/obligation_executor.py": (
                "            if record(_execute_cache_key(payload)):\n"
                "                break\n",
                "            if record(_execute_cache_key(payload)):\n"
                "                continue  # planted mutation: ignore fail-fast stop\n",
            )
        },
        command=["pytest", "tests/unit/test_obligation_executor.py::test_executor_stops_after_first_failed_obligation", "-q"],
        expected_check="§11 (the executor stops after its first named failure)",
        expect_output_contains=["test_executor_stops_after_first_failed_obligation", "failed"],
        baseline_must_not_contain=["test_executor_stops_after_first_failed_obligation && failed"],
    ),
    Mutation(
        name="obligation_release_absence_accepted",
        asserts=["obligation_release_shards_11"],
        description=(
            "Make an absent release receipt set produce no finding. The PR sentinels and "
            "benchmark remain green, so without this direction the complete finite sweep "
            "can be NOT RUN while the §11 stage exits successfully."
        ),
        edits={
            "tests/obligation_executor.py": (
                "        return [\n"
                "            \"no release shard receipts exist; the complete finite sweep is uncertified\"\n"
                "        ], {\n",
                "        return [], {  # planted mutation: missing release accepted\n",
            )
        },
        command=["pytest", "tests/unit/test_obligation_executor.py::test_missing_release_receipts_are_a_blocking_finding", "-q"],
        expected_check="§11 (a release that never ran cannot pass)",
        expect_output_contains=["test_missing_release_receipts_are_a_blocking_finding", "failed"],
        baseline_must_not_contain=["test_missing_release_receipts_are_a_blocking_finding && failed"],
    ),
    Mutation(
        name="obligation_release_shard_drops_tail",
        asserts=["obligation_release_shards_11"],
        description=(
            "Drop the final cache key from the modulo shard partition. Every completed "
            "shard could still be internally green, but their union would be one required "
            "obligation short. The structural union check must catch it by name."
        ),
        edits={
            "tests/obligation_executor.py": (
                "    return range(shard_index, cache_key_count(seeds_per_obligation), shard_count)\n",
                "    return range(shard_index, cache_key_count(seeds_per_obligation) - 1, "
                "shard_count)  # planted tail gap\n",
            )
        },
        command=["pytest", "tests/unit/test_obligation_executor.py::test_release_shards_are_complete_non_overlapping_and_order_independent", "-q"],
        expected_check="§11 (release shards are complete and non-overlapping)",
        expect_output_contains=["test_release_shards_are_complete_non_overlapping_and_order_independent",
                                "failed"],
        baseline_must_not_contain=["test_release_shards_are_complete_non_overlapping_and_order_independent && failed"],
    ),
    Mutation(
        name="obligation_shard_recommendation_without_headroom",
        asserts=["obligation_benchmark_11"],
        description=(
            "Size the release shards from the raw projection again (owner ruling 79). Chain "
            "g1b's benchmark projected 1794 s per shard at 4 shards and the shards ran "
            "2671-2857 s: the per-key cost is heavy-tailed, so a projection with no headroom "
            "packs shards to the target and the tail pushes them over it."
        ),
        edits={
            "tests/obligation_executor.py": (
                "        projected_release_seconds * SHARD_HEADROOM / TARGET_SHARD_SECONDS\n",
                "        projected_release_seconds / TARGET_SHARD_SECONDS  # planted: no headroom\n",
            )
        },
        command=["pytest", "tests/unit/test_obligation_executor.py::test_recommended_shards_leave_headroom_under_the_target", "-q"],
        expected_check="§11 (the shard recommendation leaves headroom under the 30-minute target)",
        expect_output_contains=["test_recommended_shards_leave_headroom_under_the_target", "failed"],
        baseline_must_not_contain=["test_recommended_shards_leave_headroom_under_the_target && failed"],
    ),
    Mutation(
        name="silent_handler_without_a_disposition",
        asserts=["silent_path_disposition_8"],
        description=(
            "Add an `except Exception: continue` with no recorded disposition to the "
            "render contract's sweep. This is the shape plan step 0 requires to be "
            "inventoried and §10 had two of until 2026-09-12: an obligation dropped "
            "without a word, which is how attempted work gets reported as coverage. "
            "Measured before the inventory: 19 silent handlers, all unclassified; all 19 "
            "now carry a disposition, which is why this gate is a hard zero rather than a "
            "tolerated floor."
        ),
        edits={
            "backend/app/practice_gen/validation/validate_render.py": (
                "            d = p if isinstance(p, dict) else p.__dict__\n",
                "            try:\n"
                "                pass\n"
                "            except Exception:  # planted mutation: undisclosed silent path\n"
                "                continue\n"
                "            d = p if isinstance(p, dict) else p.__dict__\n",
            )
        },
        command=["pytest", "tests/unit/test_coverage_selfcheck.py", "-q", "-p", "no:cacheprovider"],
        expected_check="§8 (every silent handler carries a recorded disposition)",
        expect_output_contains=["test_every_silent_handler_carries_a_disposition"],
        baseline_must_not_contain=["test_every_silent_handler_carries_a_disposition"],
    ),
    # ── The judgment packet's sample allocation (plan step 2) ──────────────────────
    Mutation(
        name="variant_coverage_cap_returns",
        asserts=["packet_variant_coverage_uncapped"],
        description=(
            "Put the per-node cap of 6 back on variant coverage. 975 candidate "
            "(variant, value) pairs exist across 151 nodes and 68 nodes exceed 6, so the "
            "cap left 292 pairs that NO PACKET COULD EVER CONTAIN -- 30% of the declared "
            "variant space permanently unreviewable, while §7's census floor counted "
            "CANDIDATES rather than coverage and so could not notice. A review campaign "
            "run on that allocation structurally cannot see cases the reviewer is being "
            "asked to judge, and the staleness gate then pins the blind spot in place, "
            "because it only re-renders the seeds a review already cites."
        ),
        edits={
            "backend/app/practice_gen/validation/judgment_packets.py": (
                "    for i in range(len(candidates)):\n"
                "        seed = _VARIANT_COVERAGE_SEED_FLOOR + i\n",
                "    for i in range(len(candidates)):\n"
                "        if len(variant_extra) >= 6:  # planted mutation: the cap returns\n"
                "            break\n"
                "        seed = _VARIANT_COVERAGE_SEED_FLOOR + i\n",
            )
        },
        command=["pytest", "tests/unit/test_packet_allocation.py", "-q",
                 "-p", "no:cacheprovider"],
        expected_check="packet allocation (no per-node cap on variant coverage)",
        expect_output_contains=["test_every_declared_candidate_is_attempted"],
        baseline_must_not_contain=["test_every_declared_candidate_is_attempted"],
    ),
    Mutation(
        name="packet_stops_pinning_interest",
        asserts=["packet_interest_pinned"],
        description=(
            "Stop allocating interest samples. Measured before 2026-09-12: the string "
            "`interest` appeared ZERO times in judgment_packets.py, although "
            "pipeline.run() has always accepted `student_interest`. The dimension that "
            "generates the STORY -- and so drives both contextual coherence and language "
            "appropriateness, two of the six facets -- had no allocation at all, and "
            "every review was written about the neutral default only."
        ),
        edits={
            "backend/app/practice_gen/validation/judgment_packets.py": (
                "    interest_extra = [\n"
                "        seed for seed in range(_INTEREST_SEED_FLOOR,\n",
                "    interest_extra = []\n"
                "    _unused_interest = [\n"
                "        seed for seed in range(_INTEREST_SEED_FLOOR,\n",
            )
        },
        command=["pytest", "tests/unit/test_packet_allocation.py", "-q",
                 "-p", "no:cacheprovider"],
        expected_check="packet allocation (interest is pinned explicitly)",
        expect_output_contains=["test_the_packet_actually_allocates_interest_samples"],
        baseline_must_not_contain=["test_the_packet_actually_allocates_interest_samples"],
    ),
    Mutation(
        name="attester_packet_drops_provider_variant_samples",
        asserts=["attester_provider_variant_stratification"],
        description=(
            "Drop every sample allocated to the first provider variant before the blind "
            "Attester packet is assembled. Ruling 19 judges enumerated siblings by "
            "design only when each reachable CAPABILITY_PROVIDERS variant is observed "
            "at least twice; a seed map that names samples the packet then omits is the "
            "silent-green failure this gate must catch."
        ),
        edits={
            "tests/attester_packets.py": (
                "            for mapping in exact_map:\n"
                "                variant = tuple(mapping[\"variant\"])\n",
                "            for mapping_index, mapping in enumerate(exact_map):\n"
                "                if mapping_index == 0:  # planted mutation: drop one provider variant's samples\n"
                "                    continue\n"
                "                variant = tuple(mapping[\"variant\"])\n",
            )
        },
        command=["pytest", "tests/unit/test_attester_packet_stratification.py", "-q",
                 "-p", "no:cacheprovider"],
        expected_check="provider_variant_stratification_6F",
        expect_output_contains=[
            "test_every_provider_variant_keeps_two_samples_in_the_attester_packet",
            "provider_variant_stratification_6F",
        ],
        baseline_must_not_contain=["provider_variant_stratification_6F"],
    ),
    # Owner ruling 22(b): every required clause is classified exactly once. These three
    # plant into the TRACKED file the packet builder reads, because that file -- not
    # TABLE -- is what reaches the Attester; `test_tracked_classification_passes_the_gate`
    # runs the gate on it. Each names the one failure direction it proves, so the
    # builder-equality finding that also fires cannot stand in for a broken direction.
    Mutation(
        name="clause_enumeration_drops_required_clause",
        asserts=["attester_clause_enumeration"],
        description=(
            "Remove `collect_data` from mat_g1_dp_q3_0's classification. Ruling 22(b): a "
            "required clause that is neither a stratum nor explicitly not enumerated must "
            "fail loudly by name, or a new grade's unclassified clause would reach the "
            "Attester with no stratum and no record that anyone looked."
        ),
        edits={
            "validation_reports/phase2_hardening/clause_enumeration.json": (
                '    "collect_data",\n    "one_variable",\n',
                '    "one_variable",\n',
            )
        },
        command=["pytest", "tests/unit/test_clause_enumeration.py", "-q",
                 "-p", "no:cacheprovider"],
        expected_check="clause_enumeration_22 (required clause classified 0 times)",
        expect_output_contains=[
            "test_tracked_classification_passes_the_gate",
            "mat_g1_dp_q3_0 required clause 'collect_data' is classified 0 times",
        ],
        baseline_must_not_contain=["is classified 0 times"],
    ),
    Mutation(
        name="clause_enumeration_siblings_share_selector",
        asserts=["attester_clause_enumeration"],
        description=(
            "Give mat_g2_na_q1_3's `fifties` the `twenties` selector (skip_by == 20). Two "
            "siblings on one stratum guarantee only one of them is sampled, which is the "
            "W2 failure ruling 19 was written to end."
        ),
        edits={
            "validation_reports/phase2_hardening/clause_enumeration.json": (
                '         "path": "skip_by",\n         "equals": 50\n',
                '         "path": "skip_by",\n         "equals": 20\n',
            )
        },
        command=["pytest", "tests/unit/test_clause_enumeration.py", "-q",
                 "-p", "no:cacheprovider"],
        expected_check="clause_enumeration_22 (siblings share a selector)",
        expect_output_contains=[
            "test_tracked_classification_passes_the_gate",
            "mat_g2_na_q1_3 siblings 'twenties' and 'fifties' share a selector",
        ],
        baseline_must_not_contain=["share a selector"],
    ),
    Mutation(
        name="clause_enumeration_substring_condition",
        asserts=["attester_clause_enumeration"],
        description=(
            "Turn mat_g1_mg_q1_0's `triangle` selector into a `contains` condition. "
            "Ruling 22(a): a selector observes structured generator values only; a "
            "substring op would let a stem that merely says 'triangle' count as the "
            "stratum."
        ),
        edits={
            "validation_reports/phase2_hardening/clause_enumeration.json": (
                '         "path": "answer",\n         "equals": "triangle"\n',
                '         "path": "answer",\n         "contains": "triangle"\n',
            )
        },
        command=["pytest", "tests/unit/test_clause_enumeration.py", "-q",
                 "-p", "no:cacheprovider"],
        expected_check="clause_enumeration_22 (no substring op)",
        expect_output_contains=[
            "test_tracked_classification_passes_the_gate",
            "mat_g1_mg_q1_0/triangle condition op ['contains']",
        ],
        baseline_must_not_contain=["no substring op"],
    ),
    Mutation(
        name="attester_packet_judges_needs_instrumentation_node",
        asserts=["attester_clause_enumeration"],
        description=(
            "Let the packet builder proceed past a needs_instrumentation member. Ruling "
            "22 leaves no stratum for a sibling visible only in text, so such a node must "
            "be refused rather than judged on base samples that sample it by luck."
        ),
        edits={
            "tests/attester_packets.py": (
                "        if blind:\n",
                "        if blind and False:  # planted mutation: judge a blind sibling anyway\n",
            )
        },
        command=["pytest", "tests/unit/test_clause_enumeration.py", "-q",
                 "-p", "no:cacheprovider"],
        expected_check="clause_enumeration_22 (needs_instrumentation refusal)",
        expect_output_contains=["test_needs_instrumentation_member_refuses_the_node"],
        baseline_must_not_contain=["test_needs_instrumentation_member_refuses_the_node"],
    ),
    Mutation(
        name="clause_enumeration_outside_proof_inputs",
        asserts=["attester_clause_enumeration"],
        description=(
            "Drop the clause classification from mutation_proof.INPUT_FILES. Found on "
            "2026-10-07 by reading a filed proof: the three mutations that plant into the "
            "file were recorded phase1_admissible=false, and an edit to the classification "
            "staled no proof, because validation_reports/ is otherwise harness OUTPUT."
        ),
        edits={
            "backend/app/practice_gen/validation/mutation_proof.py": (
                '    "validation_reports/phase2_hardening/clause_enumeration.json",\n)\n',
                ")\n",
            )
        },
        command=["pytest", "tests/unit/test_clause_enumeration.py", "-q",
                 "-p", "no:cacheprovider"],
        expected_check="clause_enumeration_22 (classification is a proof input)",
        expect_output_contains=["test_tracked_classification_is_a_proof_input",
                                "is not in the proof input digest"],
        baseline_must_not_contain=["is not in the proof input digest"],
    ),
    # ── §14 (f) pinned paths (owner ruling 44b; batch H4, 2026-10-13) ─────────────────────
    # §14 now renders every advertised formatter pinned at seeds 3, 17, 29. A pinned path that
    # refuses must be a NAMED finding, never a skipped path. The plant is the orchestrator's own
    # eligibility test, so every pinned render of the clean lc refuses the way an ineligible
    # formatter does in production, while its student path is untouched.
    Mutation(
        name="pinned_formatter_refuses_to_render",
        asserts=["slot_path_refused_14"],
        description=(
            "Make the orchestrator treat every pinned formatter as ineligible, so each pinned "
            "render of mat_g2_na_q3_8 raises. A §14 that skipped refused paths would report the "
            "lc clean while a teacher's pinned preview fails (owner ruling 44b)."
        ),
        edits={
            "backend/app/services/orchestrator.py": (
                "            if formatter and formatter not in available_for_d:\n",
                "            if formatter:  # planted mutation: every pinned formatter refused\n",
            )
        },
        command=["backend.app.practice_gen.validation.validate_slots", "--node-ids", "mat_g2_na_q3_8"],
        expected_check="§14 (f) a pinned path that refuses is named (ruling 44b)",
        expect_output_contains=["slot_path_refused_14 (", "mat_g2_na_q3_8: the pinned 'true_false' render at seed 3 (3 of"],
        baseline_must_not_contain=["FAIL slot_path_refused_14"],
    ),
    # ── §17 the stem review gate (owner rulings 24, 26, 44; batch H4, 2026-10-13) ───────────
    # Every plant runs §17 on mat_g2_na_q3_8 against tests/stem_review_fixtures/, whose
    # hand-written first and confirming records approve the lc's LIVE stems (baseline: 0
    # findings). Three plants change the generator (stale must fire for a template, a domain
    # and a provenance claim, ruling 44c's "both directions"), two change the harness (a
    # dropped family, drifted hash code), eight change one fixture record.
    Mutation(
        name="stem_template_edited_without_review",
        asserts=["stem_review_stale_17"],
        description=(
            "Reword the odd-number hint template. The learner now reads a stem no judge approved; "
            "a gate that compared anything less than the template text would keep the approval."
        ),
        edits={
            "backend/app/practice_gen/dna/na/division.py": (
                "             else fill(\"1 is left over, so {n} is an odd number.\", _src=('task_type',), n=n_slot)),\n",
                "             else fill(\"1 is left over, so {n} must be an odd number.\", _src=('task_type',), n=n_slot)),  # planted mutation\n",
            )
        },
        command=["backend.app.practice_gen.validation.validate_stem_review", "--node-ids", "mat_g2_na_q3_8",
                 "--review-dir", "tests/stem_review_fixtures"],
        expected_check="§17 a stem edit stales its approval (ruling 44c)",
        expect_output_contains=["stem_review_stale_17 (", "new template(s) ['1 is left over, so {n} must be an odd number.']"],
        baseline_must_not_contain=["FAIL stem_review_stale_17"],
    ),
    Mutation(
        name="stem_domain_widened_without_review",
        asserts=["stem_review_stale_17"],
        description=(
            "Add a member to the even/odd hint's remainder domain (E((0, 1)) -> E((0, 1, 2))). "
            "Nothing the learner reads changes at these seeds, but the judge approved a domain "
            "that no longer bounds the slot (ruling 44c: an E is hashed by its members)."
        ),
        edits={
            "backend/app/practice_gen/dna/na/division.py": (
                '                 n=n_slot, left=S(left, E((0, 1), "the remainder of the dividend divided by 2"))),\n',
                '                 n=n_slot, left=S(left, E((0, 1, 2), "the remainder of the dividend divided by 2"))),  # planted mutation\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_stem_review", "--node-ids", "mat_g2_na_q3_8",
                 "--review-dir", "tests/stem_review_fixtures"],
        expected_check="§17 a widened domain stales its approval (ruling 44c)",
        expect_output_contains=["stem_review_stale_17 (", "domain/provenance changed in ['2 × {half} = {twice}, and {n} − {twice} = {left}.']"],
        baseline_must_not_contain=["FAIL stem_review_stale_17"],
    ),
    Mutation(
        name="stem_provenance_changed_without_review",
        asserts=["stem_review_stale_17"],
        description=(
            "Change the division hint's template provenance (_src gains 'dividend'). §15 trusts "
            "these claims and ruling 41 says H4's judges review them, so a changed claim must "
            "stale the approval even though no rendered byte moves."
        ),
        edits={
            "backend/app/practice_gen/dna/na/division.py": (
                "            fill(\"Divide {n} by 2: how many 2s fit into {n}?\", _src=('task_type',), n=n_slot),\n",
                "            fill(\"Divide {n} by 2: how many 2s fit into {n}?\", _src=('task_type', 'dividend'), n=n_slot),  # planted mutation\n",
            )
        },
        command=["backend.app.practice_gen.validation.validate_stem_review", "--node-ids", "mat_g2_na_q3_8",
                 "--review-dir", "tests/stem_review_fixtures"],
        expected_check="§17 a changed provenance claim stales its approval (rulings 41, 44c)",
        expect_output_contains=["stem_review_stale_17 (", "domain/provenance changed in ['Divide {n} by 2: how many 2s fit into {n}?']"],
        baseline_must_not_contain=["FAIL stem_review_stale_17"],
    ),
    Mutation(
        name="stem_packet_drops_a_family",
        asserts=["stem_family_unpacketed_17"],
        description=(
            "Make the packet builder skip the first family it would print. The judge then "
            "approves an lc without ever seeing a stem the learner reads; the top-down coverage "
            "walk from each learner-read field must name it."
        ),
        edits={
            "backend/app/practice_gen/validation/stem_packets.py": (
                "    for k in order:\n",
                "    for k in order[1:]:  # planted mutation: one family never packeted\n",
            )
        },
        command=["backend.app.practice_gen.validation.validate_stem_review", "--node-ids", "mat_g2_na_q3_8",
                 "--review-dir", "tests/stem_review_fixtures"],
        expected_check="§17 every reaching family is in the packet",
        expect_output_contains=["stem_family_unpacketed_17 (", "is produced by a family the stem packet does not contain"],
        baseline_must_not_contain=["FAIL stem_family_unpacketed_17"],
    ),
    Mutation(
        name="stem_hash_code_drifts",
        asserts=["stem_review_hash_drift_17"],
        description=(
            "Change how the freshness hash canonicalises the item without bumping HASH_VERSION. "
            "Every filed lc_hash is then compared under a rule it was not computed with; the "
            "drift must be an integrity failure, not a wave of stale or fresh verdicts."
        ),
        edits={
            "backend/app/practice_gen/validation/stem_packets.py": (
                '    return hashlib.sha256(f"stem-v{HASH_VERSION}:{_dump(_canon(body))}".encode("utf-8")).hexdigest()\n',
                '    return hashlib.sha256(f"stem-v{HASH_VERSION}:{_dump(_canon(body)).lower()}".encode("utf-8")).hexdigest()  # planted mutation\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_stem_review", "--node-ids", "mat_g2_na_q3_8",
                 "--review-dir", "tests/stem_review_fixtures"],
        expected_check="§17 the freshness code is pinned against filed records",
        expect_output_contains=["stem_review_hash_drift_17 (", "without a HASH_VERSION bump"],
        baseline_must_not_contain=["FAIL stem_review_hash_drift_17"],
    ),
    Mutation(
        name="stem_review_verdict_edited",
        asserts=["stem_review_record_invalid_17"],
        description=(
            "Flip the confirming record's verdict to FAIL after filing, without the filer. A "
            "verdict is never edited (ruling 20); the reply no longer matches its digest."
        ),
        edits={},
        apply_fn=lambda: _plant_stem_reply("mat_g2_na_q3_8", "confirming",
                                           lambda r: r.update(overall="FAIL"), recompute_digest=False),
        command=["backend.app.practice_gen.validation.validate_stem_review", "--node-ids", "mat_g2_na_q3_8",
                 "--review-dir", "tests/stem_review_fixtures"],
        expected_check="§17 a filed verdict cannot be edited",
        expect_output_contains=["stem_review_record_invalid_17 (", "does not match its raw_reply_digest (edited after filing)"],
        baseline_must_not_contain=["FAIL stem_review_record_invalid_17"],
    ),
    Mutation(
        name="stem_review_quote_fabricated",
        asserts=["stem_review_quote_provenance_17"],
        description=(
            "File a confirming reply (digest coherent) whose reasoning quotes a stem the packet "
            "never printed: the judge cited content it was not shown."
        ),
        edits={},
        apply_fn=lambda: _plant_stem_reply(
            "mat_g2_na_q3_8", "confirming",
            lambda r: r.update(reasoning="Fixture, not a judgment: the stem 'Share 12 cookies among 3 friends.' "
                                         "keeps to division by 2.")),
        command=["backend.app.practice_gen.validation.validate_stem_review", "--node-ids", "mat_g2_na_q3_8",
                 "--review-dir", "tests/stem_review_fixtures"],
        expected_check="§17 quotes come from the record's own packet",
        expect_output_contains=["stem_review_quote_provenance_17 (", "'Share 12 cookies among 3 friends.'"],
        baseline_must_not_contain=["FAIL stem_review_quote_provenance_17"],
    ),
    Mutation(
        name="stem_review_identity_reused",
        asserts=["stem_review_identity_reused_17"],
        description=(
            "Stamp the confirming record with the identity already on another lc's record. One "
            "dispatch judges one lc in one role (ruling 44); a shared identity is one pass "
            "writing several verdicts."
        ),
        edits={},
        apply_fn=lambda: _plant_stem_reply(
            "mat_g2_na_q3_8", "confirming", None,
            record_change=lambda rec: rec.update(judged_by="fixture-not-a-judge-mat_g3_mg_q2_0-first")),
        command=["backend.app.practice_gen.validation.validate_stem_review", "--node-ids", "mat_g2_na_q3_8",
                 "--review-dir", "tests/stem_review_fixtures"],
        expected_check="§17 one identity per lc",
        expect_output_contains=["stem_review_identity_reused_17 (", "fixture-not-a-judge-mat_g3_mg_q2_0-first"],
        baseline_must_not_contain=["FAIL stem_review_identity_reused_17"],
    ),
    Mutation(
        name="stem_review_frame_templated",
        asserts=["stem_review_skeleton_17"],
        description=(
            "Give the confirming reply (digest coherent) the sentence frame three other lcs' "
            "fixture records already share. Four lcs on one frame is a fill-in form, not four "
            "judgments (validate_judgment._MAX_SKELETON_CLUSTER = 3)."
        ),
        edits={},
        apply_fn=lambda: _plant_stem_reply(
            "mat_g2_na_q3_8", "confirming",
            lambda r: r.update(reasoning="Fixture, not a judgment: the template '1 is left over, so {n} is an odd "
                                         "number.' was read with its domains, and nothing in it is out of scope.")),
        command=["backend.app.practice_gen.validation.validate_stem_review", "--node-ids", "mat_g2_na_q3_8",
                 "--review-dir", "tests/stem_review_fixtures"],
        expected_check="§17 reasoning frames are not templated across lcs",
        expect_output_contains=["stem_review_skeleton_17 (", "4 lcs share one overall-reasoning frame"],
        baseline_must_not_contain=["FAIL stem_review_skeleton_17"],
    ),
    Mutation(
        name="stem_review_record_removed",
        asserts=["stem_review_missing_17"],
        description=(
            "Remove both of the lc's records. An lc with no approval must be a named finding, "
            "not an lc the gate silently does not mention."
        ),
        edits={},
        apply_fn=lambda: _remove_stem_records("mat_g2_na_q3_8", ("first", "confirming")),
        command=["backend.app.practice_gen.validation.validate_stem_review", "--node-ids", "mat_g2_na_q3_8",
                 "--review-dir", "tests/stem_review_fixtures"],
        expected_check="§17 an unreviewed lc is named",
        expect_output_contains=["stem_review_missing_17 (", "mat_g2_na_q3_8: no valid stem review is filed"],
        baseline_must_not_contain=["FAIL stem_review_missing_17"],
    ),
    Mutation(
        name="stem_review_confirmer_missing",
        asserts=["stem_review_unconfirmed_17"],
        description=(
            "Remove the confirming record, leaving one judge's PASS. Ruling 44e confirms every "
            "lc: a single judge's approval clears nothing."
        ),
        edits={},
        apply_fn=lambda: _remove_stem_records("mat_g2_na_q3_8", ("confirming",)),
        command=["backend.app.practice_gen.validation.validate_stem_review", "--node-ids", "mat_g2_na_q3_8",
                 "--review-dir", "tests/stem_review_fixtures"],
        expected_check="§17 every approval is confirmed (rulings 20, 44e)",
        expect_output_contains=["stem_review_unconfirmed_17 (", "no confirming judge has filed after it"],
        baseline_must_not_contain=["FAIL stem_review_unconfirmed_17"],
    ),
    Mutation(
        name="stem_review_confirmed_fail",
        asserts=["stem_review_fail_17"],
        description=(
            "File a coherent confirming reply that FAILs the lc on one template. The later "
            "verdict stands (ruling 20), so the lc must be a named content finding."
        ),
        edits={},
        apply_fn=lambda: _plant_stem_reply(
            "mat_g2_na_q3_8", "confirming",
            lambda r: r.update(overall="FAIL", failing_families=["F01"],
                               failing_templates=["1 is left over, so {n} is an odd number."])),
        command=["backend.app.practice_gen.validation.validate_stem_review", "--node-ids", "mat_g2_na_q3_8",
                 "--review-dir", "tests/stem_review_fixtures"],
        expected_check="§17 a confirmed FAIL is a named finding, by family id (rulings 44e, 46b)",
        expect_output_contains=["stem_review_fail_17 (", "Failing: F01 '1 is left over, so {n} is an odd number.' (reached at seed"],
        baseline_must_not_contain=["FAIL stem_review_fail_17"],
    ),
    Mutation(
        name="stem_review_clause_unproducible",
        asserts=["stem_clause_unproducible_17"],
        description=(
            "File a coherent confirming reply that rules the clause '2' NOT_PRODUCIBLE. Ruling "
            "44g gates clause coverage: the lc must be named by clause."
        ),
        edits={},
        apply_fn=lambda: _plant_stem_reply(
            "mat_g2_na_q3_8", "confirming",
            lambda r: r["clauses"].update(divisor_2={"verdict": "NOT_PRODUCIBLE", "family": None, "template": None,
                                                     "reasoning": "Fixture: hand-written."})),
        command=["backend.app.practice_gen.validation.validate_stem_review", "--node-ids", "mat_g2_na_q3_8",
                 "--review-dir", "tests/stem_review_fixtures"],
        expected_check="§17 an unproducible clause is a named finding (ruling 44g)",
        expect_output_contains=["stem_clause_unproducible_17 (", "clause 'divisor_2' ('2') is ruled NOT_PRODUCIBLE"],
        baseline_must_not_contain=["FAIL stem_clause_unproducible_17"],
    ),
    # Owner ruling 46 (2026-10-14): every family says where the learner reads it, and a reply
    # names family ids beside the templates it quotes.
    Mutation(
        name="stem_field_roles_changed_without_review",
        asserts=["stem_review_stale_17"],
        description=(
            "Make the packet builder keep each field's list index (`hints[0]` instead of `hints`). "
            "What a judge reads about WHERE a family appears changed (ruling 46a), so every "
            "approval of it must go stale; a hash that left the roles out would keep it."
        ),
        edits={
            "backend/app/practice_gen/validation/stem_packets.py": (
                '        direct.setdefault(text, set()).add(where.split("[", 1)[0])\n',
                '        direct.setdefault(text, set()).add(where)  # planted mutation\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_stem_review", "--node-ids", "mat_g2_na_q3_8",
                 "--review-dir", "tests/stem_review_fixtures"],
        expected_check="§17 a family's learner-read fields are bound by freshness (ruling 46a)",
        expect_output_contains=["stem_review_stale_17 (", "domain/provenance changed in ['1 is left over, so {n} is an odd number.'"],
        baseline_must_not_contain=["FAIL stem_review_stale_17"],
    ),
    Mutation(
        name="stem_review_failing_family_mismatch",
        asserts=["stem_review_record_invalid_17"],
        description=(
            "File a coherent confirming FAIL whose failing_families name F04 while its "
            "failing_templates quote F01's template. Ids and quotes must agree (ruling 46b), or "
            "the finding names a family the judge did not mean."
        ),
        edits={},
        apply_fn=lambda: _plant_stem_reply(
            "mat_g2_na_q3_8", "confirming",
            lambda r: r.update(overall="FAIL", failing_families=["F04"],
                               failing_templates=["1 is left over, so {n} is an odd number."])),
        command=["backend.app.practice_gen.validation.validate_stem_review", "--node-ids", "mat_g2_na_q3_8",
                 "--review-dir", "tests/stem_review_fixtures"],
        expected_check="§17 failing family ids print exactly the quoted failing templates (ruling 46b)",
        expect_output_contains=["stem_review_record_invalid_17 (", "failing_families ['F04'] print the template(s)"],
        baseline_must_not_contain=["FAIL stem_review_record_invalid_17"],
    ),
    Mutation(
        name="stem_review_clause_family_mismatch",
        asserts=["stem_review_record_invalid_17"],
        description=(
            "File a coherent confirming reply whose 'division' clause names family F01 while "
            "quoting F03's template. A clause's producing family is the id, and it must print "
            "the template quoted (ruling 46b)."
        ),
        edits={},
        apply_fn=lambda: _plant_stem_reply(
            "mat_g2_na_q3_8", "confirming", lambda r: r["clauses"]["division"].update(family="F01")),
        command=["backend.app.practice_gen.validation.validate_stem_review", "--node-ids", "mat_g2_na_q3_8",
                 "--review-dir", "tests/stem_review_fixtures"],
        expected_check="§17 a clause's family id prints the quoted template (ruling 46b)",
        expect_output_contains=["stem_review_record_invalid_17 (", "clause 'division': family 'F01' is not a packet family printing"],
        baseline_must_not_contain=["FAIL stem_review_record_invalid_17"],
    ),
    # Owner ruling 47 (2026-10-14): an item bank is packeted row by row, with whether each problem
    # printed its fields from one row. mat_g1_dp_q3_0 is the fixture lc that draws from a bank.
    Mutation(
        name="stem_bank_rows_split_without_review",
        asserts=["stem_review_stale_17"],
        description=(
            "Make the packet builder print each bank row as one row per field, so which answer a "
            "question is keyed to is lost again -- the flattening ruling 47 removed. What a judge "
            "reads changed, so every approval of the bank lc must go stale."
        ),
        edits={
            "backend/app/practice_gen/validation/stem_packets.py": (
                '                        "rows": [{f: _bank_rows(dotted)[i][f] for f in flds if f in _bank_rows(dotted)[i]}\n'
                '                                 for i in shown],\n',
                '                        "rows": [{f: _bank_rows(dotted)[i][f]} for f in flds for i in shown  # planted mutation\n'
                '                                 if f in _bank_rows(dotted)[i]],\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_stem_review", "--node-ids", "mat_g1_dp_q3_0",
                 "--review-dir", "tests/stem_review_fixtures"],
        expected_check="§17 an item bank's rows are bound by freshness (ruling 47)",
        expect_output_contains=["stem_review_stale_17 (", "changed section(s) ['banks']"],
        baseline_must_not_contain=["FAIL stem_review_stale_17"],
    ),
    Mutation(
        name="stem_bank_row_mixing_unseen",
        asserts=["stem_review_stale_17"],
        description=(
            "Make the interview generator print the NEXT row's distractors beside a row's question "
            "and answer. The packet must observe that a problem's bank fields no longer come from "
            "one row (one_row_per_problem turns false), so the approval of the lc goes stale; a "
            "builder that assumed rows are drawn whole would keep it."
        ),
        edits={
            "backend/app/practice_gen/dna/dp/pictographs.py": (
                '        item = bank_fields(_INTERVIEW_POOL[seed % len(_INTERVIEW_POOL)], "backend.app.practice_gen.dna.dp.pictographs._INTERVIEW_POOL")\n',
                '        item = bank_fields(_INTERVIEW_POOL[seed % len(_INTERVIEW_POOL)], "backend.app.practice_gen.dna.dp.pictographs._INTERVIEW_POOL")\n'
                '        item["distractors"] = bank_fields(_INTERVIEW_POOL[(seed + 1) % len(_INTERVIEW_POOL)], "backend.app.practice_gen.dna.dp.pictographs._INTERVIEW_POOL")["distractors"]  # planted mutation\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_stem_review", "--node-ids", "mat_g1_dp_q3_0",
                 "--review-dir", "tests/stem_review_fixtures"],
        expected_check="§17 a problem's bank fields are observed to come from one row (ruling 47)",
        expect_output_contains=["stem_review_stale_17 (", "changed section(s) ['banks']"],
        baseline_must_not_contain=["FAIL stem_review_stale_17"],
    ),
    # Owner ruling 48 (2026-10-14): a judge judges only what the pg can print. A vocabulary gate shows
    # the one word it gives the lc (and §14 checks that word is what prints); a bank shows only the
    # rows the lc draws; a runtime slot read from the drawn row is shown as that row's field.
    # mat_g1_mg_q1_0 (gates, a shared bank) and mat_g1_dp_q3_2 (categories) are the fixture lcs.
    Mutation(
        name="gate_prints_its_other_word",
        asserts=["slot_domain_escape_14"],
        description=(
            "Swap the shape hints' 'side' gate so an lc that may not say 'sides' prints it. The §17 "
            "packet shows only the word the gate gives the lc (ruling 48), so a gate that prints its "
            "OTHER word is text no judge saw; §14 must name it."
        ),
        edits={
            "backend/app/practice_gen/dna/mg/shapes_2d.py": (
                '    sides_label = "sides" if "side" in cumulative_vocab else "straight edges"\n',
                '    sides_label = "straight edges" if "side" in cumulative_vocab else "sides"  # planted mutation\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_slots", "--node-ids", "mat_g1_mg_q1_0"],
        expected_check="§14 a vocabulary gate prints the one word it gives the lc (ruling 48)",
        expect_output_contains=["slot_domain_escape_14 (", "is the gate's other word"],
        baseline_must_not_contain=["FAIL slot_domain_escape_14"],
    ),
    Mutation(
        name="stem_gate_word_changed_without_review",
        asserts=["stem_review_stale_17"],
        description=(
            "Make the packet builder show both of a gate's words instead of the one it gives the lc. "
            "What a judge reads changed, so every approval of the gate lc must go stale."
        ),
        edits={
            "backend/app/practice_gen/validation/stem_packets.py": (
                '                        "requires_vocab": domain.requires, "prints": _canon(domain.for_vocab(vocab)),\n',
                '                        "requires_vocab": domain.requires, "prints": _canon(list(domain.members)),  # planted mutation\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_stem_review", "--node-ids", "mat_g1_mg_q1_0",
                 "--review-dir", "tests/stem_review_fixtures"],
        expected_check="§17 a gate's one word is bound by freshness (ruling 48)",
        expect_output_contains=["stem_review_stale_17 (", "domain/provenance changed in"],
        baseline_must_not_contain=["FAIL stem_review_stale_17"],
    ),
    Mutation(
        name="stem_bank_undrawn_rows_shown_without_review",
        asserts=["stem_review_stale_17"],
        description=(
            "Make the packet builder print every row of a shared bank again, drawn or not -- the "
            "over-wide packet on which a judge FAILed mat_g1_mg_q1_0 for circle rows it never draws. "
            "What a judge reads changed, so the approval must go stale."
        ),
        edits={
            "backend/app/practice_gen/validation/stem_packets.py": (
                '        shown = [i for i in carrying if i in drawn_rows]\n',
                '        shown = list(carrying)  # planted mutation\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_stem_review", "--node-ids", "mat_g1_mg_q1_0",
                 "--review-dir", "tests/stem_review_fixtures"],
        expected_check="§17 a bank shows only the rows the lc draws (ruling 48)",
        expect_output_contains=["stem_review_stale_17 (", "changed section(s) ['banks']"],
        baseline_must_not_contain=["FAIL stem_review_stale_17"],
    ),
    Mutation(
        name="stem_bank_filter_widened_unseen",
        asserts=["stem_review_stale_17"],
        description=(
            "Widen the 2-D shapes filter so the lc also draws compare-shapes rows. The packet must "
            "observe the newly drawn rows, so the approval goes stale; a builder that kept the rows "
            "it printed before would let unjudged rows reach learners."
        ),
        edits={
            "backend/app/practice_gen/dna/mg/shapes_2d.py": (
                '        and item["task_type"] == task_type\n        and item["orientation"] == orientation\n',
                '        and (item["task_type"] == task_type or (item["task_type"] == "compare_shapes" and item["answer"] in ("triangle", "square", "rectangle")))  # planted mutation\n        and item["orientation"] == orientation\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_stem_review", "--node-ids", "mat_g1_mg_q1_0",
                 "--review-dir", "tests/stem_review_fixtures"],
        expected_check="§17 the rows a bank lc draws are observed (ruling 48)",
        expect_output_contains=["stem_review_stale_17 (", "changed section(s) ['banks']"],
        baseline_must_not_contain=["FAIL stem_review_stale_17"],
    ),
    Mutation(
        name="stem_row_pairing_dropped_without_review",
        asserts=["stem_review_stale_17"],
        description=(
            "Make the packet builder stop showing a category slot as the drawn row's field, so the "
            "subject and its categories look independent again -- the packet on which a judge FAILed "
            "mat_g1_dp_q3_2. What a judge reads changed, so the approval must go stale."
        ),
        edits={
            "backend/app/practice_gen/validation/stem_packets.py": (
                '            paired[occ_key] = next(iter(cands))\n',
                '            pass  # planted mutation\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_stem_review", "--node-ids", "mat_g1_dp_q3_2",
                 "--review-dir", "tests/stem_review_fixtures"],
        expected_check="§17 a slot read from the drawn row is bound by freshness (ruling 48)",
        expect_output_contains=["stem_review_stale_17 (", "domain/provenance changed in"],
        baseline_must_not_contain=["FAIL stem_review_stale_17"],
    ),
    Mutation(
        name="stem_gate_words_merged_without_review",
        asserts=["stem_review_stale_17"],
        description=(
            "Make the packet builder key every vocabulary-gate word as ONE `{term}` family again "
            "(ruling 48e), so each gate word looks able to fill every gate slot -- the merge on which "
            "judges FAILed S441-013, S441-014 and S442-017. What a judge reads changed, so the approval "
            "of the multi-gate fixture lc must go stale."
        ),
        edits={
            "backend/app/practice_gen/validation/stem_packets.py": (
                '    if fill.slots and all(isinstance(d, G) for _n, _v, d in fill.slots):\n',
                '    if False and fill.slots and all(isinstance(d, G) for _n, _v, d in fill.slots):  # planted mutation\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_stem_review", "--node-ids", "mat_g2_na_q4_0",
                 "--review-dir", "tests/stem_review_fixtures"],
        expected_check="§17 each vocabulary-gate word is its own family (ruling 48e)",
        expect_output_contains=["stem_review_stale_17 (", "mat_g2_na_q4_0"],
        baseline_must_not_contain=["FAIL stem_review_stale_17"],
    ),
    Mutation(
        name="stem_slot_distinctness_changed_without_review",
        asserts=["stem_review_stale_17"],
        description=(
            "Make the packet builder say that slots sharing a domain repeated a value, though no "
            "render did (ruling 48d) -- the gap on which a judge FAILed mat_g1_dp_q3_2's category "
            "list. What a judge reads changed, so the approval must go stale."
        ),
        edits={
            "backend/app/practice_gen/validation/stem_packets.py": (
                '                g["distinct_in_every_render"] = first is None\n',
                '                g["distinct_in_every_render"] = False  # planted mutation\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_stem_review", "--node-ids", "mat_g1_dp_q3_2",
                 "--review-dir", "tests/stem_review_fixtures"],
        expected_check="§17 whether shared slots repeat a value is bound by freshness (ruling 48d)",
        expect_output_contains=["stem_review_stale_17 (", "domain/provenance changed in"],
        baseline_must_not_contain=["FAIL stem_review_stale_17"],
    ),
    Mutation(
        name="stem_slot_repeat_unseen",
        asserts=["stem_review_stale_17"],
        description=(
            "Make the pictograph generator print a graph's first category twice. The packet must "
            "observe that its category slots now repeat a value, so the approval goes stale; a "
            "builder that assumed distinct slots would keep it."
        ),
        edits={
            "backend/app/practice_gen/dna/dp/pictographs.py": (
                '    categories = cat_set[:num_cats] if len(cat_set) >= num_cats else (cat_set * 2)[:num_cats]\n',
                '    categories = (cat_set[:1] * 2 + cat_set[1:])[:num_cats]  # planted mutation\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_stem_review", "--node-ids", "mat_g1_dp_q3_2",
                 "--review-dir", "tests/stem_review_fixtures"],
        expected_check="§17 shared slots are observed per render to print different values (ruling 48d)",
        expect_output_contains=["stem_review_stale_17 (", "domain/provenance changed in"],
        baseline_must_not_contain=["FAIL stem_review_stale_17"],
    ),
    Mutation(
        name="stem_row_pairing_broken_unseen",
        asserts=["stem_review_stale_17"],
        description=(
            "Make the pictograph generator draw a graph's categories from the NEXT theme row, so the "
            "subject printed no longer names its categories. The packet must observe that the slot is "
            "no longer the drawn row's field, so the approval goes stale; a builder that assumed the "
            "pairing would keep it."
        ),
        edits={
            "backend/app/practice_gen/dna/dp/pictographs.py": (
                '    cat_set = theme["categories"]\n',
                '    cat_set = _THEMES[(_THEMES.index(theme) + 1) % len(_THEMES)]["categories"]  # planted mutation\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_stem_review", "--node-ids", "mat_g1_dp_q3_2",
                 "--review-dir", "tests/stem_review_fixtures"],
        expected_check="§17 a slot read from the drawn row is observed per render (ruling 48)",
        expect_output_contains=["stem_review_stale_17 (", "domain/provenance changed in"],
        baseline_must_not_contain=["FAIL stem_review_stale_17"],
    ),
    Mutation(
        name="stem_value_runs_collapsed_without_review",
        asserts=["stem_review_stale_17"],
        description=(
            "Make the packet builder show a generated number's printed values as one lowest-highest "
            "span again, hiding every gap (ruling 50b: mat_g2_na_q3_2's table factor prints 2-5 and "
            "10, shown as 2-10, and judges FAILed on 7 x 8). The approval must go stale."
        ),
        edits={
            "backend/app/practice_gen/validation/stem_packets.py": (
                '                        d["printed_runs"] = _runs_text(_runs(sorted({v for _k, v in seen_v})))\n',
                '                        d["printed_runs"] = _runs_text([[min(v for _k, v in seen_v), max(v for _k, v in seen_v)]])  # planted mutation\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_stem_review", "--node-ids", "mat_g2_na_q3_8",
                 "--review-dir", "tests/stem_review_fixtures"],
        expected_check="§17 every number a generated value printed is shown, gaps included (ruling 50b)",
        expect_output_contains=["stem_review_stale_17 (", "domain/provenance changed in"],
        baseline_must_not_contain=["FAIL stem_review_stale_17"],
    ),
    Mutation(
        name="stem_value_printed_words_dropped_without_review",
        asserts=["stem_review_stale_17"],
        description=(
            "Make the packet builder show only the first word a generated value printed (ruling 50) -- "
            "the gap in which judges guessed what {comparison} prints. The approval must go stale."
        ),
        edits={
            "backend/app/practice_gen/validation/stem_packets.py": (
                '                                        for kind, v in sorted(seen_v, key=lambda kv: (kv[0], _dump(kv[1])))]\n',
                '                                        for kind, v in sorted(seen_v, key=lambda kv: (kv[0], _dump(kv[1])))][:1]  # planted mutation\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_stem_review", "--node-ids", "mat_g1_dp_q3_2",
                 "--review-dir", "tests/stem_review_fixtures"],
        expected_check="§17 every word a generated value printed is bound by freshness (ruling 50)",
        expect_output_contains=["stem_review_stale_17 (", "domain/provenance changed in"],
        baseline_must_not_contain=["FAIL stem_review_stale_17"],
    ),
    Mutation(
        name="stem_value_sweep_prints_dropped_without_review",
        asserts=["stem_review_stale_17"],
        description=(
            "Make the packet builder ignore what the student-path sweep renders printed for a generated "
            "value (ruling 50), so it shows the enumerated renders' values only. The approval must go stale."
        ),
        edits={
            "backend/app/practice_gen/validation/stem_packets.py": (
                '            d["_printed"] |= seen_v\n',
                '            pass  # planted mutation\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_stem_review", "--node-ids", "mat_g2_na_q3_8",
                 "--review-dir", "tests/stem_review_fixtures"],
        expected_check="§17 a generated value's sweep prints reach the packet (ruling 50)",
        expect_output_contains=["stem_review_stale_17 (", "domain/provenance changed in"],
        baseline_must_not_contain=["FAIL stem_review_stale_17"],
    ),
    Mutation(
        name="stem_value_range_moved_unseen",
        asserts=["stem_review_stale_17"],
        description=(
            "Make the even/odd generator cap the number it classifies at 85, leaving every template, "
            "domain id and family as it was (measured: a key-only builder, before ruling 50, builds a "
            "byte-identical packet). The packet must observe the new printed values, so the approval "
            "goes stale."
        ),
        edits={
            "backend/app/practice_gen/dna/na/division.py": (
                '        n = rng.randint(1, n_max)\n',
                '        n = min(rng.randint(1, n_max), 85)  # planted mutation\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_stem_review", "--node-ids", "mat_g2_na_q3_8",
                 "--review-dir", "tests/stem_review_fixtures"],
        expected_check="§17 a generated value's printed values are observed per render (ruling 50)",
        expect_output_contains=["stem_review_stale_17 (", "domain/provenance changed in"],
        baseline_must_not_contain=["FAIL stem_review_stale_17"],
    ),
    # ---- H6: the retired §5/§6F gates' defects, carried (owner rulings 25, 52, 55) -------
    Mutation(
        name="carried_record_edit_goes_unseen",
        asserts=["carried_records_frozen"],
        description=(
            "Compare only the frozen records' file COUNT, not their digest. A retired §5 or §6F "
            "record whose verdict is rewritten in place (CONCERN -> PASS) then passes the freeze, "
            "and the defect it confirmed silently leaves the generator queue -- the history "
            "ruling 25 keeps read-only would be editable with nothing reporting it."
        ),
        edits={
            "backend/app/practice_gen/validation/validate_carried.py": (
                "    if live == pin:\n",
                "    if live[\"files\"] == pin[\"files\"]:  # planted mutation: count only\n",
            )
        },
        command=["pytest", "tests/unit/test_validate_carried.py", "-q", "-p", "no:cacheprovider",
                 "-k", "test_an_edited_record_breaks_the_freeze"],
        expected_check="the retired records are frozen (H6, carried_records_frozen)",
        expect_output_contains=["test_an_edited_record_breaks_the_freeze", "failed"],
        baseline_must_not_contain=["test_an_edited_record_breaks_the_freeze && failed"],
    ),
    Mutation(
        name="carried_concern_defect_dropped",
        asserts=["carried_judgment_defect_5"],
        description=(
            "Carry only FAIL sample verdicts, dropping CONCERN. 449 of the 751 carried §5 "
            "defects are per-sample, and most are CONCERN: the generator queue would lose them "
            "while the stage still printed a plausible count."
        ),
        edits={
            "backend/app/practice_gen/validation/validate_carried.py": (
                "            if isinstance(block, dict) and block.get(\"verdict\") != \"PASS\":\n"
                "                out.append(f\"{node_id}: {_sample_where(sample)}",
                "            if isinstance(block, dict) and block.get(\"verdict\") == \"FAIL\":  # planted\n"
                "                out.append(f\"{node_id}: {_sample_where(sample)}",
            )
        },
        command=["pytest", "tests/unit/test_validate_carried.py", "-q", "-p", "no:cacheprovider",
                 "-k", "test_a_sample_concern_is_carried_with_its_seed"],
        expected_check="every non-PASS §5 sample verdict is carried with its seed (H6)",
        expect_output_contains=["test_a_sample_concern_is_carried_with_its_seed", "failed"],
        baseline_must_not_contain=["test_a_sample_concern_is_carried_with_its_seed && failed"],
    ),
    Mutation(
        name="carried_stale_defect_still_reported",
        asserts=["carried_judgment_defect_5"],
        description=(
            "Keep carrying a §5 record's defects after its reviewed render stopped replaying. "
            "Ruling 55 clears such a defect (the generator changed the render) and owes a §17 "
            "re-judgment instead; without the clear, a fixed generator could never leave the "
            "queue, and the finding would name content the pipeline no longer serves."
        ),
        edits={
            "backend/app/practice_gen/validation/validate_carried.py": (
                "                                             f\"replays ({drift[0][:200]})\")\n"
                "            continue\n",
                "                                             f\"replays ({drift[0][:200]})\")\n"
                "            pass  # planted mutation: a stale record keeps its defects\n",
            )
        },
        command=["pytest", "tests/unit/test_validate_carried.py", "-q", "-p", "no:cacheprovider",
                 "-k", "test_a_stale_record_clears_and_owes_a_rejudgment"],
        expected_check="a defect clears when its reviewed render no longer replays (H6, ruling 55)",
        expect_output_contains=["test_a_stale_record_clears_and_owes_a_rejudgment", "failed"],
        baseline_must_not_contain=["test_a_stale_record_clears_and_owes_a_rejudgment && failed"],
    ),
    Mutation(
        name="carried_rejudgment_never_owed",
        asserts=["carried_defect_rejudge_owed"],
        description=(
            "Treat every lc's §17 record as filed after the retirement. A record that stopped "
            "replaying then clears its defects and owes nothing: a generator change would erase "
            "confirmed defects from the queue with no judge ever looking at the changed content."
        ),
        edits={
            "backend/app/practice_gen/validation/validate_carried.py": (
                "        if at and at > RETIRED_AT:\n",
                "        if True:  # planted mutation: every lc reads as re-judged\n",
            )
        },
        command=["pytest", "tests/unit/test_validate_carried.py", "-q", "-p", "no:cacheprovider",
                 "-k", "test_a_stale_record_clears_and_owes_a_rejudgment"],
        expected_check="a cleared carried defect owes a §17 re-judgment (H6, ruling 55)",
        expect_output_contains=["test_a_stale_record_clears_and_owes_a_rejudgment", "failed"],
        baseline_must_not_contain=["test_a_stale_record_clears_and_owes_a_rejudgment && failed"],
    ),
    Mutation(
        name="carried_contradiction_dropped",
        asserts=["carried_capability_defect_6F"],
        description=(
            "Skip a NOT_PROVIDED verdict whose capability has more than one formatter provider. "
            "Most CONTRADICTED capabilities name several formatters, so most of the 78 would "
            "leave the queue; the test compares the carried set with the retired gate's own "
            "CONTRADICTED lines on two lcs."
        ),
        edits={
            "backend/app/practice_gen/validation/validate_carried.py": (
                "            if verdict is None or verdict.get(\"verdict\") != \"NOT_PROVIDED\" or cap not in VC.CAPABILITY_PROVIDERS:\n",
                "            if verdict is None or verdict.get(\"verdict\") != \"NOT_PROVIDED\" or cap not in VC.CAPABILITY_PROVIDERS"
                " or len(VC.CAPABILITY_PROVIDERS[cap].get(\"formatters\", [])) > 1:  # planted\n",
            )
        },
        command=["pytest", "tests/unit/test_validate_carried.py", "-q", "-p", "no:cacheprovider",
                 "-k", "test_carried_capabilities_equal_the_retired_gate"],
        expected_check="every standing CONTRADICTED capability is carried (H6, ruling 55)",
        expect_output_contains=["test_carried_capabilities_equal_the_retired_gate", "failed"],
        baseline_must_not_contain=["test_carried_capabilities_equal_the_retired_gate && failed"],
    ),
    # ---- ruling 52: every content finding names its lc, a witness seed, an owed build -------
    Mutation(
        name="content_finding_seed_stripped",
        asserts=["content_finding_named"],
        description=(
            "Strip the seed from §1J's real singular-after-many finding (both the `seed N` and "
            "the `seed=N` of its Reproduce call). A generator agent reading the queue would "
            "then be told an lc prints '401 prayer journal' with no render to reproduce -- the "
            "shape ruling 52 forbids. Planted at the stage's real site, caught on its real "
            "findings for mat_g2_na_q2_2."
        ),
        edits={
            "backend/app/practice_gen/validation/validate_language.py": (
                "                        f\"{node_id}: seed {seed} {where} writes '{count} {written}' -- a count \"\n"
                "                        f\"of {count} before a phrase the generator's own noun inventory \"\n"
                "                        f\"declares SINGULAR ({source}). Text: {text[:160]!r}. Reproduce: \"\n"
                "                        f\"PracticeOrchestrator.generate_problem(node_id='{node_id}', \"\n"
                "                        f\"seed={seed}, is_student_path=True). Owed: inflect the noun for its \"\n",
                "                        f\"{node_id}: {where} writes '{count} {written}' -- a count \"  # planted\n"
                "                        f\"of {count} before a phrase the generator's own noun inventory \"\n"
                "                        f\"declares SINGULAR ({source}). Text: {text[:160]!r}. Reproduce: \"\n"
                "                        f\"PracticeOrchestrator.generate_problem(node_id='{node_id}', \"\n"
                "                        f\"is_student_path=True). Owed: inflect the noun for its \"\n",
            )
        },
        command=["pytest", "tests/unit/test_validate_naming.py", "-q", "-p", "no:cacheprovider",
                 "-k", "test_a_real_1J_finding_is_named"],
        expected_check="ruling 52: a content finding names its witness seed (content_finding_named)",
        expect_output_contains=["test_a_real_1J_finding_is_named", "failed"],
        baseline_must_not_contain=["test_a_real_1J_finding_is_named && failed"],
    ),
    Mutation(
        name="content_naming_left_out_of_verdict",
        asserts=["content_finding_named"],
        description=(
            "Compute the naming problems but leave them out of the verdict. run_all would then "
            "print FAIL content_finding_named and still exit 2: an unnamed finding would sit in "
            "the generator queue, which is ruling 23's exit test failing silently."
        ),
        edits={
            "backend/app/practice_gen/validation/run_all.py": (
                "    integrity += [f\"content_finding_named: {p}\" for p in naming]\n",
                "    integrity += []  # planted mutation: naming never reaches the verdict\n",
            )
        },
        command=["pytest", "tests/unit/test_validate_naming.py", "-q", "-p", "no:cacheprovider",
                 "-k", "test_an_unnamed_content_finding_fails_integrity"],
        expected_check="ruling 52: an unnamed content finding fails integrity (exit 1)",
        expect_output_contains=["test_an_unnamed_content_finding_fails_integrity", "failed"],
        baseline_must_not_contain=["test_an_unnamed_content_finding_fails_integrity && failed"],
    ),
    Mutation(
        name="content_naming_accepts_truncation",
        asserts=["content_finding_named"],
        description=(
            "Stop noticing '... and N more' under a content block. A stage could then print 15 "
            "of 423 findings and the other 408 would never be reported by name -- what every "
            "stage did before ruling 52, and what hid 742 of §5's findings."
        ),
        edits={
            "backend/app/practice_gen/validation/validate_naming.py": (
                "            current[\"truncated\"] = True\n",
                "            current[\"truncated\"] = False  # planted mutation\n",
            )
        },
        command=["pytest", "tests/unit/test_validate_naming.py", "-q", "-p", "no:cacheprovider",
                 "-k", "test_a_truncated_or_empty_block_is_a_problem"],
        expected_check="ruling 23: every content finding is printed (no truncation)",
        expect_output_contains=["test_a_truncated_or_empty_block_is_a_problem", "failed"],
        baseline_must_not_contain=["test_a_truncated_or_empty_block_is_a_problem && failed"],
    ),
    # ---- ruling 54: a seed reproduces the same problem in every process (§18) ---------------
    Mutation(
        name="distractors_iterate_a_set",
        asserts=["render_hash_order_dependent_18"],
        description=(
            "Build one shapes_2d bank row's distractors by iterating a set of strings (a row "
            "mat_g1_mg_q1_1 draws on 22 of its paths, measured 2026-10-17), the "
            "shape of the comparing_ordering defect ruling 54 measured (81 renders on 4 lcs). "
            "On the clean lc mat_g1_mg_q1_1 the row's answer choices then come out in "
            "PYTHONHASHSEED order: a seed printed in a finding would not reproduce the problem "
            "in another process."
        ),
        edits={
            "backend/app/practice_gen/dna/mg/shapes_2d.py": (
                '        "distractors": ["triangle", "they are different", "neither"],\n',
                '        "distractors": list({"triangle", "they are different", "neither"}),  # planted mutation\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_determinism", "--node-ids", "mat_g1_mg_q1_1"],
        expected_check="§18 a seed reproduces the same problem under two PYTHONHASHSEEDs (ruling 54)",
        expect_output_contains=["FAIL render_hash_order_dependent_18", "mat_g1_mg_q1_1: seed"],
        baseline_must_not_contain=["FAIL render_hash_order_dependent_18"],
    ),
    Mutation(
        name="determinism_children_render_different_scopes",
        asserts=["determinism_harness_18"],
        description=(
            "Hand the second render child only the first lc of the scope. The two children then "
            "enumerate different paths, and a comparison over the keys they share would call the "
            "tree deterministic while half of it was never rendered twice. §18 must refuse to "
            "compare unlike path sets, as integrity."
        ),
        edits={
            "backend/app/practice_gen/validation/validate_determinism.py": (
                '            [sys.executable, "-c", _CHILD, str(out), ",".join(node_ids or [])],\n',
                '            [sys.executable, "-c", _CHILD, str(out), ",".join((node_ids or [])[:1] '
                'if hs == HASH_SEEDS[1] else (node_ids or []))],  # planted mutation\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_determinism",
                 "--node-ids", "mat_g1_mg_q1_0,mat_g1_mg_q1_2"],
        expected_check="§18 the two render children enumerate the same paths (integrity)",
        expect_output_contains=["FAIL determinism_harness_18", "enumerated different paths"],
        baseline_must_not_contain=["FAIL determinism_harness_18"],
    ),
    # ---- owner ruling 57: §2C reverse, a served formatter must be advertised --------------
    Mutation(
        name="served_formatter_left_unadvertised",
        asserts=["formatters_served_are_advertised"],
        description=(
            "Exclude number_line_read from mat_g1_na_q1_0's advertised set while the student "
            "path keeps serving it (measured in-process 2026-10-17: 10 of 40 seeds). The Lab "
            "menu, the §1 matrix and the §11 obligation manifest then all omit a formatter "
            "pupils receive -- the shape found on 16 lcs, 262 renders, that ruling 57 gates."
        ),
        edits={
            "backend/app/practice_gen/_generated_formatter_exclusions.py": (
                "NODE_FORMATTER_EXCLUSIONS: Dict[str, List[str]] = {\n",
                "NODE_FORMATTER_EXCLUSIONS: Dict[str, List[str]] = {\n"
                "    \"mat_g1_na_q1_0\": [\"number_line_read\"],  # planted mutation\n",
            )
        },
        command=["backend.app.practice_gen.validation.validate_compat", "--only", "served",
                 "--node-ids", "mat_g1_na_q1_0"],
        expected_check="§2C reverse (a formatter the student path serves must be advertised; ruling 57)",
        expect_output_contains=["FAIL formatters_served_are_advertised",
                                "mat_g1_na_q1_0: seed && 'number_line_read'"],
        baseline_must_not_contain=["FAIL formatters_served_are_advertised"],
    ),
    # ---- owner ruling 53: the §6 Phase 1 floor is gone; H-02 pays capability_contract ------
    Mutation(
        name="capability_content_absorbed_again",
        asserts=["capability_contract"],
        description=(
            "Let Phase 1 pass on content findings, as the floor did until 2026-10-17. The five "
            "named draw gaps -- and a sixth -- would print PASS and leave the generator queue; "
            "ruling 53 reports every one by name. Pays `capability_contract`, the rollup label "
            "run_all prints for §6's content, unproven since 2026-09-08."
        ),
        edits={
            "backend/app/practice_gen/validation/validate_capability.py": (
                "    return bool(tagged)\n",
                "    return any(label != CONTENT_ROLLUP for label, _f in tagged)  # planted mutation\n",
            )
        },
        command=["pytest", "tests/unit/test_verdict.py", "-q", "-p", "no:cacheprovider",
                 "-k", "test_one_capability_content_finding_exits_2_and_is_printed_by_name"],
        expected_check="§6 Phase 1 content is reported by name, never absorbed (ruling 53)",
        expect_output_contains=["test_one_capability_content_finding_exits_2_and_is_printed_by_name",
                                "failed"],
        baseline_must_not_contain=["test_one_capability_content_finding_exits_2_and_is_printed_by_name && failed"],
    ),
    # ---- H-02: the census floors, proven on their counting path --------------------------
    Mutation(
        name="census_counts_a_hollowed_suite",
        asserts=["census_unit_tests"],
        description=(
            "Count only one test file's tests inside the census (`-k test_tree_state`), the "
            "measurement a hollowed-out suite would produce. (`-k` matching NOTHING makes pytest "
            "print 'no tests collected', which the census reports as an unparseable count -- "
            "caught, but not on the floor comparison this proves.) Until 2026-10-17 this floor was "
            "allowlisted as self-referential: proving it seemed to need shrinking the real "
            "suite under the harness. Planting on the COUNT path proves the floor comparison "
            "and the collect-and-parse it reads, without touching a test."
        ),
        edits={
            "backend/app/practice_gen/validation/validate_census.py": (
                '        [sys.executable, "-m", "pytest", "tests/unit", "-q", "--collect-only",\n',
                '        [sys.executable, "-m", "pytest", "tests/unit", "-q", "--collect-only",'
                ' "-k", "test_tree_state",  # planted mutation\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_census"],
        expected_check="§7 census: the unit-test floor (H-02)",
        expect_output_contains=["FAIL census", "unit_tests= && is below the floor"],
        baseline_must_not_contain=["FAIL census"],
    ),
    Mutation(
        name="census_counts_a_truncated_corpus",
        asserts=["census_mutations"],
        description=(
            "Count only the first 100 registered mutations, the measurement a corpus that lost "
            "most of its proofs would produce. Allowlisted until 2026-10-17 as self-referential "
            "(a mutation that deletes mutations); planting on the count proves the floor without "
            "deleting one."
        ),
        edits={
            "backend/app/practice_gen/validation/validate_census.py": (
                "    return len(MUTATIONS)\n",
                "    return len(MUTATIONS[:100])  # planted mutation\n",
            )
        },
        command=["backend.app.practice_gen.validation.validate_census"],
        expected_check="§7 census: the mutation-count floor (H-02)",
        expect_output_contains=["FAIL census", "mutations=100 is below the floor"],
        baseline_must_not_contain=["FAIL census"],
    ),
    # ---- H-02: §1C-reverse's crash variants and the curriculum gate ------------------------
    Mutation(
        name="excluded_variant_raises_wrong_exception",
        asserts=["reverse_compatibility_check_crash", "reverse_curriculum_gate_check_crash"],
        description=(
            "Make the orchestrator's refusal of a forced DNA that cannot serve the request raise "
            "TypeError instead of ValueError. Both §1C-reverse probes -- an excluded variant x "
            "formatter pair and a curriculum-gated variant -- reach that one refusal, so both "
            "now see a crash where a named refusal belongs. Measured on the real path first "
            "(2026-10-17): the adapter's own raise is never reached by these probes; planting "
            "it (with the orchestrator's marking disabled) made them read 'did not raise'. "
            "mat_g2_mg_q4_3 executes both probes (geometric_lines' draw_construct is gated "
            "at G2 Q4)."
        ),
        edits={
            "backend/app/services/orchestrator.py": (
                "                raise ValueError(f\"Forced DNA '{forced_dna}' not compatible or supported for node '{node_id}'\")\n",
                "                raise TypeError(f\"Forced DNA '{forced_dna}' not compatible or supported for node '{node_id}'\")  # planted mutation\n",
            ),
        },
        command=["backend.app.practice_gen.validation.validate_matrix", "--node", "mat_g2_mg_q4_3"],
        expected_check="§1C-reverse (a refused combination must raise ValueError, not crash)",
        expect_output_contains=["reverse_compatibility_check_crash && raised wrong exception",
                                "reverse_curriculum_gate_check_crash && raised wrong exception"],
        baseline_must_not_contain=["raised wrong exception"],
    ),
    Mutation(
        name="curriculum_gate_lets_variant_through",
        asserts=["reverse_curriculum_gate_check"],
        description=(
            "Disable both curriculum gates for a variant not yet available at the lc's grade "
            "and quarter: the orchestrator's disqualification and generate_context's raise. "
            "geometric_lines' draw_construct then serves at mat_g2_mg_q4_3 (G2 Q4), content the "
            "Lab hides from teachers until a later quarter. Both are planted together, as "
            "`silent_substitution` learned for the formatter gates."
        ),
        edits={
            "backend/app/services/orchestrator.py": (
                "                        if not is_variant_available_at(d, var_name, str(var_val), _node_grade, _node_quarter):\n"
                "                            dna_compatible = False\n"
                "                            break\n",
                "                        pass  # planted mutation: curriculum disqualification disabled\n",
            ),
            "backend/app/practice_gen/generators/base_generator.py": (
                "            if not is_variant_available_at(dna.concept, var_name, str(opt_val), grade, quarter):\n"
                "                raise ValueError(\n",
                "            if False:  # planted mutation: curriculum gate disabled\n"
                "                raise ValueError(\n",
            ),
        },
        command=["backend.app.practice_gen.validation.validate_matrix", "--node", "mat_g2_mg_q4_3"],
        expected_check="§1C-reverse (a curriculum-gated variant must be refused)",
        expect_output_contains=["reverse_curriculum_gate_check && did not raise an error"],
        baseline_must_not_contain=["Curriculum-gate violation"],
    ),
    # ---- H-02: concept gating of distractors -----------------------------------------------
    Mutation(
        name="distractor_from_an_untaught_concept",
        asserts=["concept_gating"],
        description=(
            "Stop the generator filtering ErrorPatterns by the lc's cumulative concepts. On "
            "mat_g1_na_q1_7 (addition, grade 1) the wrong-operation pattern `ar_wrong_op` "
            "needs a concept the lc has not met, so its distractor -- a misconception a pupil "
            "cannot yet hold -- reaches the options. §1D-concepts reads distractors_provenance "
            "against the same cumulative concepts; measured 2026-10-17: 21 (lc, DNA) pairs carry "
            "such a pattern, and this lc is one."
        ),
        edits={
            "backend/app/practice_gen/generators/base_generator.py": (
                "        ep for ep in dna.error_patterns\n"
                "        if ep.required_concept in cumulative_concepts\n",
                "        ep for ep in dna.error_patterns\n"
                "        if True  # planted mutation: concept gate on distractors removed\n",
            )
        },
        command=["backend.app.practice_gen.validation.validate_matrix", "--node", "mat_g1_na_q1_7"],
        expected_check="§1D concept gating (a distractor from an ErrorPattern past the lc's concepts)",
        expect_output_contains=["concept_gating && ar_wrong_op"],
        baseline_must_not_contain=["concept_gating"],
    ),
    # ---- H-02: §1B monotonicity --------------------------------------------------------------
    Mutation(
        name="log_axis_maps_backwards",
        asserts=["monotonicity"],
        description=(
            "Invert the production logarithmic mapper, so a higher difficulty scalar maps to a "
            "LOWER magnitude ceiling on every logarithmic axis (counting's range among them). "
            "§1B's ceilings for log axes are computed through this same mapper "
            "(`axes_catalog.log_scale_value`, ONE copy), so the plant lands where the check "
            "reads; the linear branch is the harness's own arithmetic and cannot be planted "
            "from production. Proven on mat_g1_na_q1_0 (counting)."
        ),
        edits={
            "backend/app/practice_gen/axes_catalog.py": (
                "    raw = math.pow(10, log_min + t * (log_max - log_min))\n",
                "    raw = math.pow(10, log_max - t * (log_max - log_min))  # planted mutation\n",
            )
        },
        command=["backend.app.practice_gen.validation.validate_matrix", "--node", "mat_g1_na_q1_0"],
        expected_check="§1B difficulty monotonicity across the scalar sweep",
        expect_output_contains=["monotonicity_range && Monotonicity violation"],
        baseline_must_not_contain=["Monotonicity violation"],
    ),
    # ---- H-02: §1H's regression half ------------------------------------------------------------
    Mutation(
        name="visual_check_silently_stops_on_a_node",
        asserts=["coverage_regression_1H"],
        description=(
            "Stop recording that §4 ran. mat_g1_na_q1_0 serves visual payloads and ran §4 on "
            "the recorded run (validation_reports/check_coverage_baseline.json), so it now "
            "silently stops exercising a check applicability cannot predict from structure. "
            "`node_dropped_from_check` proves the applicability half; this proves the "
            "comparison against the last recorded run."
        ),
        edits={
            "backend/app/practice_gen/validation/validate_matrix.py": (
                '                            executed.add("§4")\n',
                '                            pass  # planted mutation: §4 no longer recorded\n',
            )
        },
        command=["backend.app.practice_gen.validation.validate_matrix", "--node", "mat_g1_na_q1_0"],
        expected_check="§1H regression (a node stops exercising a check it ran on the recorded run)",
        expect_output_contains=["§1H coverage regression: 1 node(s)", "mat_g1_na_q1_0: stopped exercising ['§4']"],
        baseline_must_not_contain=["stopped exercising"],
    ),
    # ---- §4 visual schema, proven at the adapter's runtime gate (owner ruling 65) -------------
    # Owner ruling 65 (2026-10-21) RETIRED `visual_payload_breaks_schema_behind_disabled_gate`:
    # it planted the adapter's runtime gate OFF to reach a matrix re-check that, measured over
    # all 7,285 validate_slots.paths() renders, can never fire with the gate on. §4 is proven
    # at the gate itself instead, with the gate ON.
    Mutation(
        name="visual_payload_refused_by_the_adapter_gate",
        asserts=["visual_schema_integrity"],
        description=(
            "Give every NumberLine payload a content_type its schema's pattern rejects, just "
            "before the adapter's runtime VisualSchemaRegistry.validate -- the gate left ON. "
            "The adapter must refuse the payload with the named VisualSchemaViolation and the "
            "matrix must report it as visual_schema_integrity by TYPE (owner ruling 65). The "
            "plant sits in apply_formatter because every served problem passes it exactly once "
            "(measured 2026-10-21) and no later step writes visual_params."
        ),
        edits={
            "backend/app/practice_gen/adapter.py": (
                "    if problem.is_visual and problem.visual_params:\n"
                "        VisualSchemaRegistry.validate(problem.visual_type, problem.visual_params)\n",
                "    if problem.visual_type == \"NumberLine\" and problem.visual_params:\n"
                "        problem.visual_params[\"content_type\"] = \"planted_unknown\"  # planted mutation: payload broken, gate ON\n"
                "    if problem.is_visual and problem.visual_params:\n"
                "        VisualSchemaRegistry.validate(problem.visual_type, problem.visual_params)\n",
            )
        },
        command=["backend.app.practice_gen.validation.validate_matrix", "--node", "mat_g1_na_q1_0"],
        expected_check="§4 visual payload schema, enforced by the adapter's runtime gate (ruling 65)",
        expect_output_contains=["visual_schema_integrity && gate refused a 'NumberLine' payload"],
        baseline_must_not_contain=["gate refused a"],
    ),
]

# The templated-review mutation cannot be a literal find/replace: each review's
# prose differs per node, so an anchor would have to hardcode four rationales and
# would go stale the moment any node is re-reviewed. It edits the JSON structurally
# instead, and returns the same {path: original_text} map so `_restore` is unchanged.



def _invert_number_line_axis() -> Dict[Path, str]:
    """
    Swap start/end in every number-line payload the formatter builds.

    A find/replace cannot do this: the `"start": start_val, "end": end_val` pair occurs
    three times in the file and the harness (correctly) refuses an anchor that matches
    more than once rather than letting it land somewhere unintended.
    """
    path = REPO_ROOT / "backend/app/practice_gen/formatters/visual/fmt_number_line.py"
    original = path.read_text(encoding="utf-8")
    pair = '"start": start_val,\n            "end": end_val,'
    swapped = '"start": end_val,\n            "end": start_val,'
    if pair not in original:
        raise ValueError(
            "mutation 'inverted_number_line': the start/end payload pair moved in "
            "fmt_number_line.py. Update the anchor rather than loosening it -- a "
            "mutation that no longer reaches the formatter proves nothing about §1G."
        )
    path.write_text(original.replace(pair, swapped), encoding="utf-8")
    return {path: original}


def _plant_inverted_bound() -> Dict[Path, str]:
    """Make get_node_competency_bounds hand back an inverted (min, max) range."""
    path = REPO_ROOT / "backend" / "app" / "practice_gen" / "registry.py"
    original = path.read_text(encoding="utf-8")
    marker = "def get_node_competency_bounds("
    if marker not in original:
        raise ValueError(
            "mutation 'malformed_competency_bound': get_node_competency_bounds moved. "
            "Update the anchor rather than loosening it."
        )
    idx = original.index(marker)
    body_start = original.index("\n", original.index(":", idx)) + 1
    injected = (
        "    # planted mutation: hand back an inverted range\n"
        "    import os as _os\n"
        "    if _os.environ.get('MUTATION_INVERT_BOUND', '1') == '1':\n"
        "        return {'range': (100, 1)}\n"
    )
    path.write_text(original[:body_start] + injected + original[body_start:], encoding="utf-8")
    return {path: original}



def _plant_wildcard_provider(capability: str) -> Dict[Path, str]:
    """
    Rewrite one CAPABILITY_PROVIDERS entry so its only provider is the generic textual
    family -- the August 2026 shape.

    Done by locating the entry rather than by matching its literal text: a real provider
    line carries a 27-key `bounds` catch-all and runs past 600 characters, and an anchor
    that long goes stale on any unrelated edit to the same entry. The locate-and-replace
    still fails loudly if the entry is absent.
    """
    path = REPO_ROOT / "backend/app/practice_gen/validation/validate_capability.py"
    text = path.read_text(encoding="utf-8")
    pattern = re.compile(rf"^([ \t]*)'{re.escape(capability)}':[^\n]*\n", re.MULTILINE)
    matches = pattern.findall(text)
    if len(matches) != 1:
        raise ValueError(
            f"mutation 'wildcard_provider': found {len(matches)} entries for "
            f"'{capability}' in CAPABILITY_PROVIDERS, expected exactly 1. The table "
            f"moved; repoint the mutation rather than loosening it."
        )
    indent = matches[0]
    replacement = f"{indent}'{capability}': {{'formatters': ['mcq', 'cloze']}},\n"
    path.write_text(pattern.sub(replacement, text, count=1), encoding="utf-8")
    return {path: text}






def _require_fresh_sample(node_id: str, sample: Dict, mutation: str) -> Dict:
    """
    Assert a fixture sample still renders what its record says, and return the render.

    §6F reports the FIRST problem it finds per record and stops. So a fixture whose stem
    has drifted answers with the stem finding no matter what is planted underneath it,
    and the plant is scored SURVIVED even though the check works perfectly. That is
    Scaling Mandate 2's second cause, and it is invisible unless the plant says so:
    `attestation_option_drift` passed on its own and then survived in the full-table run
    after unrelated content work moved mat_g2_na_q2_8's rng stream.

    Raising here converts that into a named failure that tells the next agent exactly
    which fixture moved and what it moved to, instead of a hole reported in the harness
    where the hole is really in the test.
    """
    from backend.app.practice_gen.validation.judgment_packets import _render_sample

    current = _render_sample(node_id, sample["seed"])
    was = " ".join(str(sample.get("question_text", "")).split())
    now = " ".join(str(current.get("question_text", "")).split())
    if was != now:
        raise ValueError(
            f"mutation {mutation!r}: fixture {node_id} seed {sample['seed']} is already "
            f"STALE ON THE STEM, so §6F reports that and never reaches the branch this "
            f"mutation plants in. The check is not what moved -- the content is.\n"
            f"  recorded: {was[:110]!r}\n"
            f"  renders : {now[:110]!r}\n"
            f"Repoint the fixture to a record whose stem still matches."
        )
    return current






def _plant_contradicted_entry(capability: str) -> Dict[Path, str]:
    """
    Put back a provider entry that a filed Attester verdict says does not provide.

    Located rather than literal-matched: the entry is *absent* by design (it was
    deleted on the verdict), so there is no anchor text to match. It is re-inserted
    immediately after the table's opening brace.
    """
    path = REPO_ROOT / "backend/app/practice_gen/validation/validate_capability.py"
    text = path.read_text(encoding="utf-8")
    m = re.search(r"^CAPABILITY_PROVIDERS[^\n=]*=\s*\{\n", text, re.MULTILINE)
    marker = m.group(0) if m else ""
    if not marker:
        raise ValueError(
            "mutation 'contradicted_attestation': could not locate the "
            "CAPABILITY_PROVIDERS table opening. The module moved; repoint the mutation."
        )
    if f"'{capability}':" in text:
        raise ValueError(
            f"mutation 'contradicted_attestation': {capability!r} is already registered, "
            f"so re-adding it proves nothing. This mutation requires the entry to be "
            f"absent (deleted on an Attester ruling)."
        )
    injected = marker + f"    '{capability}': {{'variants': [('task_type', 'draw_construct')]}},\n"
    path.write_text(text.replace(marker, injected, 1), encoding="utf-8")
    return {path: text}


def _plant_unsanctioned_requires_ignore() -> Dict[Path, str]:
    """
    Drop a competency word into `requires_ignore` without sanctioning it in the lock.

    This is the cheapest possible way to silence a §6B coverage finding: §6B's own
    message offers two remedies -- "declare the requirement they describe, or list them
    in 'requires_ignore' with the reason" -- and the second costs nothing. Ignoring a
    competency word is a curriculum ruling (docs/pgen_rulings.md R-5, owner 2026-09-11:
    human-authored, verifiable by git history), so the lock file is what makes taking
    that remedy a visible, isolated act instead of a silent one.
    """
    import json

    path = REPO_ROOT / "data" / "skeletons" / "vocab_annotation.json"
    text = path.read_text(encoding="utf-8")
    data = json.loads(text)
    node = data["nodes"].get(_IGNORE_LOCK_NODE)
    if node is None:
        raise ValueError(
            f"mutation 'unsanctioned_requires_ignore': {_IGNORE_LOCK_NODE} is not in "
            f"vocab_annotation.json. Repoint the fixture."
        )
    planted = "planted_unsanctioned_word"
    ig = node.get("requires_ignore") or []
    if planted in ig:
        raise ValueError(
            f"mutation 'unsanctioned_requires_ignore': {planted!r} is already present, "
            f"so planting it proves nothing."
        )
    node["requires_ignore"] = ig + [planted]
    path.write_text(json.dumps(data, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")
    return {path: text}


def _plant_stale_generated_graph() -> Dict[Path, str]:
    """
    Drift the GENERATED graph away from a fresh build of its skeleton, in a field that
    is neither `requires` nor `requires_ignore`.

    Until 2026-09-10 the sync gate compared those two fields alone, and the graph
    checked in at 8cb8dd22 differed from a fresh build in `cumulative_concepts` on 18
    nodes -- the ground truth §1D's NOT_YET_KNOWN gating reads. The gate's own stated
    failure mode ("§6 validates a stale copy, silently and indefinitely") was live on
    disk, one field over from where it was looking.

    Plants a concept the skeleton does not imply, which is the shape the real drift had.
    """
    import json

    path = REPO_ROOT / "data" / "knowledge_graph_g1_3.json"
    text = path.read_text(encoding="utf-8")
    data = json.loads(text)
    node = data["nodes"].get(_STALE_GRAPH_NODE)
    if node is None or not isinstance(node.get("cumulative_concepts"), list):
        raise ValueError(
            f"mutation 'stale_generated_graph': {_STALE_GRAPH_NODE} carries no "
            f"'cumulative_concepts' list to drift. Repoint the mutation; do not narrow "
            f"the comparison back to two fields."
        )
    node["cumulative_concepts"] = sorted(
        set(node["cumulative_concepts"]) | {"planted_stale_concept"})
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return {path: text}


def _plant_orphan_provider() -> Dict[Path, str]:
    """
    Re-add a provider entry under a capability id NO node requires.

    Every other §6 check starts from a node's `requires`, so an orphan entry is read by
    none of them -- never attested, never contradicted, never provision-checked -- while
    sitting ready to pre-approve the first future node whose competency extracts that id.
    `draw_lines` was in exactly this state until 2026-09-10, left behind when
    `draw_line_relationships` was unregistered on an Attester's NOT_PROVIDED ruling.
    """
    path = REPO_ROOT / "backend/app/practice_gen/validation/validate_capability.py"
    text = path.read_text(encoding="utf-8")
    m = re.search(r"^CAPABILITY_PROVIDERS[^\n=]*=\s*\{\n", text, re.MULTILINE)
    if not m:
        raise ValueError(
            "mutation 'orphan_provider': could not locate the CAPABILITY_PROVIDERS table "
            "opening. The module moved; repoint the mutation."
        )
    if f"'{_ORPHAN_PROVIDER}':" in text:
        raise ValueError(
            f"mutation 'orphan_provider': {_ORPHAN_PROVIDER!r} is already registered, so "
            f"re-adding it proves nothing. This mutation requires the entry to be absent."
        )
    injected = m.group(0) + (
        f"    '{_ORPHAN_PROVIDER}': "
        f"{{'variants': [('task_type', 'draw_construct')], 'formatters': ['mcq']}},\n"
    )
    path.write_text(text.replace(m.group(0), injected, 1), encoding="utf-8")
    return {path: text}




def _apply(mutation: Mutation) -> Dict[Path, str]:
    """Apply every edit, returning original contents for restoration."""
    if mutation.apply_fn is not None:
        if mutation.edits:
            raise ValueError(
                f"mutation '{mutation.name}': declares both `edits` and `apply_fn`. "
                f"Pick one -- two restore paths is how a mutation harness leaves the "
                f"tree dirty."
            )
        return mutation.apply_fn()

    # TWO PASSES, and the split is the whole point. Until 2026-09-24 this was one loop
    # that validated an anchor and wrote that file before looking at the next one, so a
    # multi-file plant whose SECOND anchor had moved left the FIRST file planted in
    # production source: the exception escaped `_apply` before it returned `originals`,
    # so `run_mutation_recorded`'s `finally` had nothing to restore, `_IN_FLIGHT` was
    # only updated on the line AFTER `_apply` returned, and no marker was ever written.
    # A real planted bug, in real source, with every recovery path blind to it -- the
    # same class of escape that put `"is_correct": False` into the API route on
    # 2026-09-23. The anchor preflight made it unlikely, never impossible; a preflight
    # is a separate copy of the rule, which is the defect shape this repo keeps paying
    # for.
    #
    # PASS 1 reads and validates EVERY anchor and writes nothing, so the common failure
    # (a moved anchor) cannot leave a partial plant at all. PASS 2 registers each file in
    # `_IN_FLIGHT` and refreshes the marker BEFORE its write lands, so a failure the
    # preflight cannot predict -- ENOSPC, a read-only file, a kill between writes -- is
    # still recoverable by the signal/atexit handler and by startup recovery.
    planned: List[tuple] = []
    for rel, (find, replace) in mutation.edits.items():
        path = REPO_ROOT / rel
        if not path.exists():
            raise FileNotFoundError(
                f"mutation '{mutation.name}': target file '{rel}' does not exist. "
                f"The mutation harness is stale relative to the tree."
            )
        text = path.read_text(encoding="utf-8")
        count = text.count(find)
        if count != 1:
            raise ValueError(
                f"mutation '{mutation.name}': anchor for '{rel}' matched {count} times, expected "
                f"exactly 1. The source moved; update the anchor rather than loosening it.\n"
                f"  anchor: {find!r}"
            )
        planned.append((path, text, text.replace(find, replace)))

    originals: Dict[Path, str] = {}
    for path, text, mutated in planned:
        originals[path] = text
        _IN_FLIGHT[path] = text
        _write_marker()
        path.write_text(mutated, encoding="utf-8")
    return originals



# ---------------------------------------------------------------------------------
# Kill-safe restore.
#
# `run_mutation` restores in a `finally`, which covers exceptions and clean exits and
# nothing else. On 2026-08-26 a 10-minute tool timeout sent SIGTERM mid-mutation and the
# `finally` never ran: `orchestrator.py` was left carrying
# `if formatter == 'true_false': valid_dnas = []` and had to be restored from git by
# hand. A harness that plants bugs in real source MUST NOT be able to leave one behind --
# the next run would then measure a tree it silently corrupted.
#
# Three layers, because each covers what the others cannot:
#   * signal handlers (SIGTERM/SIGINT) -- the timeout and Ctrl-C cases;
#   * atexit -- any other interpreter shutdown;
#   * an on-disk marker holding the ORIGINAL text -- SIGKILL, power loss, OOM, where no
#     handler runs at all. The next start finds it and restores before doing anything.
#
# The marker is PER INVOCATION (`MUTATION_IN_FLIGHT-<pid>-<uuid4>.json`), 2026-09-23.
# Until then it was one fixed path shared by every run, so on 2026-09-23 -- when two
# agents ran the corpus concurrently -- a run exiting normally deleted the OTHER run's
# marker; that run was then killed and its plant survived with no record. Four plants
# escaped into the worktree and two reached commits. Same defect class as
# `tests/frontend_renderer.py`'s fixed path (owner ruling 8), but inside the safety
# mechanism itself. Recovery therefore scans EVERY marker and replays only those whose
# owning pid is dead; a marker whose pid is live belongs to a run still in flight, whose
# plant is SUPPOSED to be in the tree, so it is never reverted -- and this run refuses to
# start, because measuring beside another run's live plant is the contention that
# produced the spurious SURVIVED records.
#
# BLIND SPOTS, named: liveness is `kill(pid, 0)`, so a dead run whose pid the OS has
# reused reads as live and is refused-on rather than replayed (fail-safe direction: the
# operator is told, nothing is reverted wrongly). A marker only exists while a plant is
# in flight, so this refuses a concurrent start only when the other run is mid-plant; it
# is NOT a lock, and two runs started between plants are not serialised here. The
# per-mutation digest re-check in main() is what catches that case, after the fact.
# ---------------------------------------------------------------------------------

_IN_FLIGHT: Dict[Path, str] = {}
_MARKER_DIR = REPO_ROOT / "local_only" / "scratch"
_MARKER_GLOB = "MUTATION_IN_FLIGHT*.json"
# The bare legacy name carries no pid: whatever wrote it is pre-fix code, so it is
# treated as orphaned and replayed.
_MARKER_NAME = re.compile(r"^MUTATION_IN_FLIGHT(?:-(?P<pid>\d+)-(?P<uuid>[0-9a-f]{32}))?\.json$")


def _new_marker_path() -> Path:
    """This invocation's own marker. Unique per (pid, uuid4), never shared."""
    return _MARKER_DIR / f"MUTATION_IN_FLIGHT-{os.getpid()}-{uuid.uuid4().hex}.json"


_MARKER = _new_marker_path()


def _write_back(path: Path, text: str) -> None:
    """
    Put a planted file's original text back AND drop bytecode compiled from the plant.

    EVERY restore path goes through here -- the normal `_restore`, the signal/atexit
    `_restore_in_flight`, and startup recovery -- so the rule lives in one place.

    Why the bytecode half exists (found 2026-09-23 by executing, not reading): a planted
    command that exits in under a second -- `phase_ref_misassigned` takes 0.88s -- lets
    the restore land in the SAME whole second as the plant. When the plant is also the
    same byte length, CPython's `.pyc` freshness check (source mtime in whole seconds,
    plus size) accepts the bytecode compiled from the PLANT, so the planted bug keeps
    running from `__pycache__` after the source is byte-identical again. Nothing else
    sees it: `restored_clean` reads source text and `input_digest` excludes `.pyc`. In
    the 2026-09-23 corpus it turned seven §6 baselines red (`capability_phase_partition_6`
    citing §6D) until a later mutation happened to rewrite `_manifest.py`, and those
    seven scored INVALID -- the benign outcome; a plant whose bytecode survives into a
    shard or `run_all` would be measured as the tree.

    BLIND SPOT, named: this removes `__pycache__/<stem>.*.pyc` beside the file only. A
    `PYTHONPYCACHEPREFIX` redirect, or bytecode already loaded into a live interpreter,
    is not reached; neither is used by this runner's subprocesses today.
    """
    path.write_text(text, encoding="utf-8")
    if path.suffix == ".py":
        for pyc in (path.parent / "__pycache__").glob(f"{path.stem}.*.pyc"):
            pyc.unlink(missing_ok=True)


def _write_marker() -> None:
    """Persist what is planted, so a kill -9 is still recoverable."""
    _MARKER.parent.mkdir(parents=True, exist_ok=True)
    _MARKER.write_text(
        json.dumps({str(k): v for k, v in _IN_FLIGHT.items()}, ensure_ascii=False),
        encoding="utf-8",
    )


def _clear_marker() -> None:
    _MARKER.unlink(missing_ok=True)


def _restore_in_flight(reason: str) -> None:
    if not _IN_FLIGHT:
        _clear_marker()
        return
    print(f"\n!! {reason}: restoring {len(_IN_FLIGHT)} planted file(s) before exit",
          file=sys.stderr)
    for path, text in _IN_FLIGHT.items():
        try:
            _write_back(path, text)
        except OSError as exc:  # say which file is still dirty; never swallow it
            print(f"!! COULD NOT RESTORE {path}: {exc}", file=sys.stderr)
    _IN_FLIGHT.clear()
    _clear_marker()


def _pid_is_live(pid: int) -> bool:
    """`kill(pid, 0)`: delivers nothing, only asks whether the pid exists."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True   # exists, owned by someone else
    return True


def recover_orphaned_mutation() -> bool:
    """
    Restore every mutation a killed run left planted. Returns True if it restored any.

    Runs before anything else in main(): measuring a tree that still carries a planted
    bug is worse than not measuring at all, because every result would look like a real
    finding.

    Scans ALL markers, not this invocation's: a killed run's marker carries the killed
    run's pid. A marker whose pid is still live is another run's plant in flight -- it is
    left untouched, and this raises SystemExit naming it, because a run measured beside
    another run's live plant produces spurious results.
    """
    if not _MARKER_DIR.exists():
        return False
    restored_any = False
    live: List[str] = []
    for marker in sorted(_MARKER_DIR.glob(_MARKER_GLOB)):
        match = _MARKER_NAME.match(marker.name)
        if match is None:
            raise SystemExit(
                f"FATAL: {marker} looks like a mutation kill-safety marker but its name "
                f"does not parse as MUTATION_IN_FLIGHT-<pid>-<uuid4>.json. A run may have "
                f"been killed mid-mutation. Inspect it, restore any files it names by hand, "
                f"delete it, and re-run."
            )
        pid = int(match.group("pid")) if match.group("pid") else None
        if pid is not None and _pid_is_live(pid):
            live.append(f"{marker.name} (pid {pid})")
            continue
        try:
            planted = json.loads(marker.read_text(encoding="utf-8"))
        except (ValueError, OSError) as exc:
            raise SystemExit(
                f"FATAL: {marker} exists but is unreadable ({exc}). A previous run was "
                f"killed mid-mutation and the tree may still carry a planted bug. Restore "
                f"the files named in git status by hand, delete the marker, and re-run."
            )
        if planted:
            print(f"!! a previous run (pid {pid if pid is not None else 'unknown'}) was "
                  f"killed mid-mutation; restoring {len(planted)} file(s)", file=sys.stderr)
        for path_str, text in planted.items():
            target = Path(path_str)
            # Display only -- a path outside the repo must not abort the restore. Crashing
            # while recovering is the worst possible moment to crash: it leaves the tree
            # planted AND the marker in place.
            try:
                shown = target.relative_to(REPO_ROOT)
            except ValueError:
                shown = target
            print(f"   restoring {shown}", file=sys.stderr)
            _write_back(target, text)
            restored_any = True
        marker.unlink()
    if live:
        raise SystemExit(
            f"FATAL: another mutation run is live and has a plant in the tree right now: "
            f"{live}. Its planted source is SUPPOSED to be there and was not touched. Two "
            f"runs in one worktree revert each other's plants and publish spurious "
            f"SURVIVED records -- wait for it to finish, or stop it by pid, then re-run."
        )
    return restored_any


def _install_kill_safety() -> None:
    import atexit
    import signal

    atexit.register(lambda: _restore_in_flight("interpreter exiting"))

    def _handler(signum, _frame):
        _restore_in_flight(f"received signal {signum}")
        raise SystemExit(128 + signum)

    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        try:
            signal.signal(sig, _handler)
        except (ValueError, OSError):
            pass  # not the main thread, or the platform lacks it


def _restore(originals: Dict[Path, str]) -> None:
    for path, text in originals.items():
        _write_back(path, text)
        _IN_FLIGHT.pop(path, None)
    _write_marker() if _IN_FLIGHT else _clear_marker()


def _run(mutation: Mutation) -> Tuple[int, str]:
    proc = subprocess.run(
        _ENV_PREFIX + mutation.command,
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=1800,
    )
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def _marker_present(marker: str, output: str) -> bool:
    """A plain substring, or -- with ' && ' -- several substrings on the SAME line."""
    if " && " not in marker:
        return marker in output
    parts = [p for p in marker.split(" && ") if p]
    return any(all(p in line for p in parts) for line in output.splitlines())


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def run_mutation(mutation: Mutation) -> Tuple[bool, str]:
    """
    Apply, run, restore. Returns (detected, evidence-line).

    Kept as the two-value entry point callers already use; `run_mutation_recorded`
    carries the full result. Detection means the validator exited non-zero *and*, where
    the mutation declares them, its output carried the expected markers — an unrelated
    crash is not proof the assertion works.
    """
    result = run_mutation_recorded(mutation)
    return result["detected"], result["diagnostic_line"]


def run_mutation_recorded(mutation: Mutation) -> Dict[str, Any]:
    """
    Apply, run, restore — and record everything a proof record needs to be checkable.

    The returned dict is the proof record MINUS the digests the caller adds after
    restoration (`input_digest`), because a digest taken while a bug is planted describes
    a tree that only existed for the length of the run.

    `restored_clean` is observed, not assumed: every planted file is read back and
    compared against the text this runner saved before planting. A `finally` that ran is
    not evidence that a write succeeded, and the one thing a harness that edits real
    source may never do is leave one behind quietly.
    """
    record: Dict[str, Any] = {
        "schema_version": mutation_proof.SCHEMA_VERSION,
        "mutation": mutation.name,
        "definition_digest": mutation_proof.definition_digest(mutation),
        "asserts": sorted(mutation.asserts or ()),
        "command": list(mutation.command),
        "expected_check": mutation.expected_check,
        "expect_output_contains": list(mutation.expect_output_contains or ()),
        "baseline_must_not_contain": list(mutation.baseline_must_not_contain or ()),
        "baseline_exit": None,
        "baseline_markers_already_present": [],
        "planted_exit": None,
        "observed_markers": {},
        "diagnostic_line": "",
        "detected": False,
        "mutated_paths": [],
        "restored_clean": False,
        "environment": mutation_proof.environment_fingerprint(),
        "started_at": _now(),
        "finished_at": None,
    }

    # A validator that is already failing will "detect" anything. Mandate 5 requires a
    # clean baseline, not merely absence of one chosen marker: an unrelated red can alter
    # control flow, truncate output, or prevent the planted path from being reached.
    base_code, before = _run(mutation)
    record["baseline_exit"] = base_code
    already = [m for m in mutation.baseline_must_not_contain
               if _marker_present(m, before)]
    record["baseline_markers_already_present"] = already
    if base_code != 0 or already:
        reasons = []
        if base_code != 0:
            reasons.append(f"baseline exited {base_code}")
        if already:
            reasons.append(f"already reports {already}")
        record["diagnostic_line"] = (
            f"INVALID — the unmutated command {' and '.join(reasons)}; this mutation "
            f"cannot distinguish the planted bug from a pre-existing failure."
        )
        record["restored_clean"] = True   # nothing was planted
        record["finished_at"] = _now()
        return record

    originals: Dict[Path, str] = {}
    try:
        originals = _apply(mutation)
        _IN_FLIGHT.update(originals)
        _write_marker()
        record["mutated_paths"] = sorted(mutation_proof._rel(p) for p in originals)
        code, output = _run(mutation)
        record["planted_exit"] = code
    finally:
        if originals:
            _restore(originals)
            record["restored_clean"] = all(
                path.exists() and path.read_text(encoding="utf-8") == text
                for path, text in originals.items()
            )
        else:
            record["restored_clean"] = True

    record["observed_markers"] = {
        m: _marker_present(m, output) for m in mutation.expect_output_contains
    }
    record["finished_at"] = _now()

    if code == 0:
        record["diagnostic_line"] = "SURVIVED — validator exited 0 with the bug planted."
        return record

    missing = [m for m, seen in record["observed_markers"].items() if not seen]
    if missing:
        record["diagnostic_line"] = (
            f"exited {code} but output lacked expected marker(s): {missing}"
        )
        return record

    record["detected"] = True
    record["diagnostic_line"] = f"exit {code} — {_first_failure_line(output)}"
    return record


def _first_failure_line(output: str) -> str:
    """Pull the first line that reads like a failure, for the evidence table."""
    for raw in output.splitlines():
        line = raw.strip()
        if not line:
            continue
        low = line.lower()
        if any(tok in low for tok in ("fail", "error", "drift", "traceback", "raise")):
            return line[:220]
    return output.strip().splitlines()[-1][:220] if output.strip() else "(no output)"


def main() -> int:
    ap = argparse.ArgumentParser(description="Mutation-test the pg validation harness.")
    ap.add_argument("--only", help="Run a single mutation by name.")
    ap.add_argument("--list", action="store_true", help="List mutation names and exit.")
    args = ap.parse_args()

    if args.list:   # plants nothing, so it may run beside a live run
        for m in MUTATIONS:
            print(f"{m.name:24s} {m.description}")
        return 0

    # Before anything that plants: undo every mutation a killed run left planted (refusing
    # if another run is live), and arm the handlers so this run cannot leave one either.
    recover_orphaned_mutation()
    _install_kill_safety()

    selected = MUTATIONS
    if args.only:
        selected = [m for m in MUTATIONS if m.name == args.only]
        if not selected:
            print(f"No mutation named '{args.only}'. Use --list.")
            return 2

    print("=" * 78)
    print(f"MUTATION TESTING THE VALIDATION HARNESS ({len(selected)} mutation(s))")
    print("=" * 78)

    # Most mutations invoke `validate_matrix --node X`, and a single-node run REPLACES
    # validation_reports/matrix_report.json with a report covering that one node. The
    # hardening supervisor reads that file as its §1 evidence, so an unguarded mutation
    # run silently destroys tree-wide §1 coverage and leaves the queue unmeasurable.
    # Snapshot it here and put it back, the same way file edits are restored.
    _matrix_report = REPO_ROOT / "validation_reports" / "matrix_report.json"
    _matrix_backup = _matrix_report.read_bytes() if _matrix_report.exists() else None

    # The digest of the tree the proofs describe, taken on a CLEAN tree before anything
    # is planted. Re-taken after every mutation: a run that cannot restore the bytes it
    # started from has no business publishing evidence about them.
    clean_digest = mutation_proof.input_digest()
    print(f"\ninput digest (clean tree): {clean_digest[:16]}  "
          f"proofs -> {mutation_proof.PROOF_DIR.relative_to(REPO_ROOT)}/")

    results: List[Tuple[Mutation, bool, str]] = []
    unpublished: List[str] = []
    try:
        for i, m in enumerate(selected, 1):
            print(f"\n[{i}/{len(selected)}] {m.name}: {m.description}")
            print(f"    expected catcher: {m.expected_check}")
            record = run_mutation_recorded(m)
            detected, evidence = record["detected"], record["diagnostic_line"]
            results.append((m, detected, evidence))
            print(f"    {'DETECTED' if detected else 'SURVIVED'}: {evidence}")

            # Publish only after restoration, and only once the tree is byte-identical to
            # the one the digest describes. Anything else and the proof would bind a
            # result to source that is not what ran.
            after = mutation_proof.input_digest()
            if after != clean_digest:
                unpublished.append(m.name)
                print(f"    !! PROOF NOT PUBLISHED: the input tree changed during this "
                      f"mutation ({clean_digest[:12]} -> {after[:12]}). The tree was not "
                      f"restored to the bytes the run started from, or another process "
                      f"edited it. Nothing in validation_reports/mutation_proofs/ was "
                      f"written for {m.name}.", file=sys.stderr)
                continue
            outside = mutation_proof.paths_outside_input_set(record["mutated_paths"])
            record["input_digest"] = clean_digest
            record["paths_outside_input_set"] = outside
            record["phase1_admissible"] = not outside
            path = mutation_proof.write_proof(record)
            if outside:
                print(f"    proof filed (NOT Phase-1 admissible: edits {outside}) "
                      f"-> {path.relative_to(REPO_ROOT)}")
    finally:
        if _matrix_backup is None:
            _matrix_report.unlink(missing_ok=True)
        else:
            _matrix_report.write_bytes(_matrix_backup)

    print("\n" + "=" * 78)
    print("MUTATION SUMMARY")
    print("=" * 78)
    for m, detected, evidence in results:
        print(f"  {'PASS' if detected else 'FAIL'}  {m.name:24s} {m.expected_check}")
    caught = sum(1 for _, d, _ in results if d)
    print(f"\n{caught}/{len(results)} mutations detected.")
    if unpublished:
        print(f"\n!! {len(unpublished)} proof(s) NOT published because the tree moved "
              f"under them: {unpublished}. §8 will report the affected assertions as "
              f"unproven until those mutations are re-run on a quiet tree.")
        return 1
    if caught != len(results):
        print("A surviving mutation is a hole in the harness, not a harmless gap:")
        for m, detected, _ in results:
            if not detected:
                print(f"  - {m.name}: nothing enforces {m.expected_check}")
        return 1
    print("Praise God — the verifier verifies.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
