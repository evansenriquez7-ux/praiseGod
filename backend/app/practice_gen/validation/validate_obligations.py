"""
§11 — the student-path obligation manifest and executor hold themselves to production.

WHY THIS IS A GATE AND NOT JUST A REPORT
----------------------------------------
Plan step 0B (`H-04`) asks for a machine-generated obligation manifest derived from the
production student route, and gives it an acceptance test with a sharp edge: "two
independent derivations agree on the reachable count". That is not ceremony. The plan
itself carried a recorded figure of 4,325 obligations across 463 node/DNA/formatter
pairs, the probe that produced it is NOT on disk, and **neither number reproduces** from
any candidate model (measured 2026-09-12: 3,063 / 5,238 / 2,950 / 5,060 depending on the
scope and whether assignments are summed or crossed). A count nobody can re-derive is a
number, not evidence -- so the manifest derives it twice, by two different traversals of
the production tables, and this check fails if they disagree.

The second direction is the one the enumeration found on its first run. §2B and §2C
already gate "a formatter a node ADVERTISES must be servable". Nothing gated the reverse:
a formatter REGISTERED in `adapter.FORMATTER_ROUTES` that no node can ever receive. Five
exist, in two distinct classes:

  * `fill_in_blank`, `numeric_input`, `ten_frame` -- registered routes that **no DNA
    declares** in COMPATIBILITY. Nothing can select them at all.
  * `balance_scale` (missing_number) and `table_read` (pictographs) -- declared by a DNA,
    but every node mapped to that DNA excludes them through NODE_FORMATTER_EXCLUSIONS.

A FLOOR, NOT A HARD ZERO -- AND WHY
------------------------------------
Scaling Mandate 5 says a gate whose baseline is already red cannot be told apart from the
noise it sits in, so it is activated at the measured count and may only SHRINK. Driving it
to zero means deciding whether each dead route should be deleted or wired to a node, and
that is a curriculum question (a formatter may exist for a grade not yet built), not one
this harness may answer on its own. Recording the number and refusing to let it grow is
what the harness can honestly do today.

EXECUTION, BENCHMARK, AND SHARDS
--------------------------------
The first 1,000-entry benchmark proved why enumeration alone was insufficient: 152 entries
the first manifest called reachable were refused by the production route. Instrumentation
located the cause at a curriculum-gate call that passed `node_id` where the predicate is
DNA-keyed. The corrected manifest contains 4,293 base obligations and crosses every one
with 27 interest requests and four experiences (463,644 finite obligations). A 1,000-cache-
key, four-worker benchmark executes 4,000 represented obligations and is digest-bound to
the current source. The fast PR control executes fixed sentinels spanning every node, DNA,
formatter, interest request, experience, and continuous seed slot.

The release tier uses five deterministic seeds per finite obligation. It caches the common
generator/formatter result across the four terminal experience wrappers, producing 579,555
cache keys that represent 2,318,220 executions. Shards own cache indices by modulo, so a
complete set is non-overlapping and its union is mechanically the manifest.

KNOWN LIMITATIONS (Scaling Mandate 6)
-------------------------------------
  * The PR tier is partial. It runs fixed cross-family sentinels plus base obligations a
    caller explicitly identifies as changed. Only complete release receipts prove the full
    finite sweep.
  * No release receipts is a named failure. A missing, overlapping, stale, failed, or
    over-budget shard also fails; only a complete current union passes.
  * Continuous axes move together at each scalar representative; their Cartesian product
    and behavior between representatives remain unproved.
  * `None` interest means automatic seeded selection, not neutral content. A named theme
    outside a grade band also falls back automatically. H-05 owns the question of whether
    silently ignoring a requested theme is acceptable; this executor proves the request
    path executes, not that every theme changes every rendered item.
  * **Two derivations agreeing does not make the model right.** Both read the same
    production tables. They catch a transcription error in either traversal, not a
    misunderstanding shared by both.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parents[4]

# §8 inventory: the assertions this module can independently fail on.
ASSERTIONS = (
    "obligation_derivations_agree",   # two traversals of one production fact disagree
    "obligation_routes_reachable",    # a registered route no obligation can reach
    "obligation_dimension_coverage_11",  # a finite/continuous dimension shrank
    "obligation_execution_11",        # a declared-reachable sentinel is refused
    "obligation_rejections_refused_11",  # a predicate rejection that production serves
    "obligation_benchmark_11",        # benchmark absent, stale, failing, or over budget
    "obligation_release_shards_11",   # release absent/incomplete/overlapping/stale
)

# MEASURED 2026-09-12: 5, in the two classes named in the docstring. Until 2026-10-17 a
# shrink-only floor of 5 absorbed them and printed PASS. Owner ruling 53: each unreachable
# route is a named CONTENT finding (`route '<name>'` + ruling 52's substitute + owed build),
# so a sixth is reported by name. Proven by a mutation scoped with `--routes` to a route
# whose baseline is reachable.

# Measured after the executor exposed and the manifest fixed a DNA-keyed curriculum-gate
# argument bug. Floors may only rise; a legitimate shrink is a ground-truth change.
#
# LOWERED 2026-09-29 by exactly the measured shrink, a ground-truth change on ONE node:
# mat_g2_na_q2_2 reads "Solve problems involving ADDITION with sums up to 1000,
# including problems involving money", but registry bound no money_peso operation, so
# its obligations swept add/subtract/find_change/add_or_subtract and seed 605 served
# change-making. Binding operation=add_amounts removed only subtraction routes and
# duplicate addition labels on that node; every other node's obligation set is
# byte-identical (diffed against c1366b94~1). Measured before -> after: discrete
# 4306 -> 4249 (-57), continuous crossings 18909 -> 18567 (-342), finite
# 465048 -> 458892 (-6156). Each floor moved by that delta, keeping its prior slack.
#
# LOWERED 2026-10-02 by exactly the measured shrink, a ground-truth change under owner
# ruling 15 (medium clauses served by set composition). Diffed with the composition
# switched off: every removed obligation is a (composed node, dropped text formatter)
# pair, 0 added, 0 unattributable. Measured before -> after: discrete 4249 -> 3861
# (-388), continuous crossings 18567 -> 16737 (-1830), finite 458892 -> 416988
# (-41904). Each floor moved by that delta, keeping its prior slack.
#
# LOWERED 2026-10-05 by exactly the measured shrink on mat_g1_mg_q1_0. The
# MATATAG clause names shapes "of different size and in different orientation";
# text-only mcq/categorize cannot show either property. Toggling only that node's
# COMPOSED entry yields 3861 -> 3849 base (-12), 16737 -> 16701 continuous
# crossings (-36), and 416988 -> 415692 finite (-1296). Full obligation-key diff:
# 0 added; all 12 removed keys are this node's mcq/categorize routes; every
# other node's key set is byte-identical. Prior slack is unchanged.
BASE_OBLIGATION_FLOOR = 3812       # 3824 - 12
FINITE_OBLIGATION_FLOOR = 411_696  # 412_992 - 1_296
CONTINUOUS_CROSSING_FLOOR = 16_554  # 16_590 - 36
REQUIRED_RESPONSE_MODES = {
    "click", "drag", "error_detect", "fill_in_blank", "mcq", "true_false",
}


def route_findings(unreachable: List[str]) -> List[str]:
    """One named content finding per registered route no obligation can reach (ruling 53)."""
    return [
        f"route {route!r}: registered in adapter.FORMATTER_ROUTES, but no obligation can reach "
        f"it -- no DNA declares it, or every lc that could serve it excludes it. Witness: ruled "
        f"substitute (ruling 52): an unreachable route has no lc and no render. Owed: declare "
        f"it in a DNA that can serve it, or deregister it."
        for route in unreachable
    ]


def _print_routes(findings: List[str]) -> None:
    if findings:
        print(f"  FAIL obligation_routes_reachable ({len(findings)}):")
        for finding in findings:  # every content finding, by name (ruling 23)
            print(f"    - {finding}")
    else:
        print("  PASS obligation_routes_reachable: every registered route is reached by an obligation")


def collect_findings() -> Tuple[List[str], List[str]]:
    """(integrity findings, the registered routes no obligation can reach)."""
    sys.path.insert(0, str(REPO_ROOT))
    from tests.obligation_manifest import build_budget

    findings: List[str] = []
    budget = build_budget()

    counts = budget["counts"]
    alt = budget["independent_derivation"]
    if not alt["agrees"]:
        findings.append(
            f"obligation_derivations_agree: the node-first traversal counts "
            f"{counts['node_dna_formatter_pairs']} (node, DNA, formatter) pairs and "
            f"{counts['discrete_obligations']} discrete obligations; the formatter-first "
            f"traversal counts {alt['pairs']} and {alt['discrete_obligations']}. Two "
            f"derivations of one production fact disagree, so neither is evidence of the "
            f"reachable space."
        )

    unreachable = list(budget["derived_coverage"]["formatters_no_obligation_can_reach"])

    execution = budget["execution_model"]
    dimension_failures: List[str] = []
    if counts["discrete_obligations"] < BASE_OBLIGATION_FLOOR:
        dimension_failures.append(
            f"base obligations {counts['discrete_obligations']} < floor "
            f"{BASE_OBLIGATION_FLOOR}"
        )
    if counts["continuous_class_crossings"] < CONTINUOUS_CROSSING_FLOOR:
        dimension_failures.append(
            f"continuous crossings {counts['continuous_class_crossings']} < floor "
            f"{CONTINUOUS_CROSSING_FLOOR}"
        )
    if execution["finite_obligations"] < FINITE_OBLIGATION_FLOOR:
        dimension_failures.append(
            f"finite obligations {execution['finite_obligations']} < floor "
            f"{FINITE_OBLIGATION_FLOOR}"
        )
    if execution["experience"]["multiplier"] < 4:
        dimension_failures.append("fewer than four production experience wrappers")
    if execution["student_interest_request"]["multiplier"] < 27:
        dimension_failures.append("fewer than 27 interest request paths")
    if execution["seed_slot_scalars"][:3] != [0.0, 0.5, 1.0]:
        dimension_failures.append(
            "seed slots no longer cover min boundary, interior, and max boundary"
        )
    if dimension_failures:
        findings.append(
            "obligation_dimension_coverage_11: " + "; ".join(dimension_failures)
        )

    # The modulo sharding algorithm is checked against the real current cache-key count.
    # This costs no generation and makes a dropped tail item a named failure.
    from tests.obligation_executor import cache_key_count, shard_indices

    shard_count = 6
    expected_keys = cache_key_count()
    shard_key_count = sum(len(shard_indices(i, shard_count)) for i in range(shard_count))
    if shard_key_count != expected_keys:
        findings.append(
            f"obligation_release_shards_11: modulo shards cover {shard_key_count} "
            f"cache keys, expected {expected_keys}"
        )
    return findings, unreachable


# Owner ruling 72: the seeds every FORMATTER_VARIANT_SUPPORT rejection is executed at.
REJECTION_SEEDS = (3, 17, 29)


def _rejection_findings() -> Tuple[List[str], dict]:
    """
    Every route the manifest rejects as FORMATTER_VARIANT_SUPPORT must be refused by
    production (owner ruling 72). INTEGRITY.

    The manifest, §1C's matrix and `lab_portal_equivalence` all take their reachable space
    from `validate_matrix.formatter_refused_at_node`, a second statement of the
    orchestrator's eligibility rule. When it wrongly calls a route refused, those checks
    simply stop sweeping it -- nothing executes a rejection -- so the drift was silent:
    on 2026-10-21 it called 26 advertised, served routes refused (a composite scope
    sentinel compared literally; ruling 70). This executes each rejection, forced to its
    DNA, at REJECTION_SEEDS; a rejection production SERVES at any of them is a finding by
    lc + DNA + formatter + seed. Baseline at landing: 3 rejections, all refused at all 3
    seeds (Scaling Mandate 5).

    NAMED LIMITS: three seeds, the explicit (Lab) path and no profile -- a rejection served
    only at another seed or under a caller-supplied profile is not seen; and it checks the
    predicate's REJECTIONS only (an obligation production refuses is
    `lab_portal_equivalence`'s and the release executor's to see).
    """
    sys.path.insert(0, str(REPO_ROOT))
    from tests.obligation_manifest import enumerate_obligations
    from backend.app.services.orchestrator import PracticeOrchestrator

    _, rejections = enumerate_obligations()
    checked = [r for r in rejections if r.rule == "FORMATTER_VARIANT_SUPPORT"]
    findings: List[str] = []
    for r in checked:
        for seed in REJECTION_SEEDS:
            served = True
            try:
                PracticeOrchestrator.generate_problem(
                    node_id=r.node_id, seed=seed, formatter=r.formatter, forced_dna=r.dna,
                    is_student_path=False)
            except Exception:
                # DISPOSITION: checked -- a refusal (any exception) is what the rejection
                # asserts; only a SERVED route is the finding, recorded below.
                served = False
            if served:
                findings.append(
                    f"obligation_rejections_refused_11: {r.node_id} [{r.dna} / {r.formatter}] "
                    f"seed {seed}: formatter_refused_at_node rejects this route "
                    f"({r.detail[:80]}), but production SERVED it. §1 and §11 stop sweeping a "
                    f"route the predicate rejects, so a pupil-facing route is going "
                    f"unvalidated. Reproduce: PracticeOrchestrator.generate_problem("
                    f"node_id={r.node_id!r}, seed={seed}, formatter={r.formatter!r}, "
                    f"forced_dna={r.dna!r}, is_student_path=False). Owed: make "
                    f"formatter_refused_at_node ask what the orchestrator asks (ruling 70).")
                break
    return findings, {"rejections": len(checked), "seeds": len(REJECTION_SEEDS)}


def _benchmark_findings() -> List[str]:
    from tests.obligation_executor import (
        BENCHMARK_PATH,
        base_manifest_digest,
        finite_obligation_count,
        represented_execution_count,
        source_input_digest,
    )

    if not BENCHMARK_PATH.exists():
        return [f"obligation_benchmark_11: missing {BENCHMARK_PATH.relative_to(REPO_ROOT)}"]
    try:
        benchmark = json.loads(BENCHMARK_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"obligation_benchmark_11: unreadable benchmark artifact: {exc}"]

    errors: List[str] = []
    if benchmark.get("schema_version") != 1:
        errors.append("unsupported schema_version")
    if benchmark.get("manifest_digest") != base_manifest_digest():
        errors.append("manifest digest is stale")
    if benchmark.get("source_input_digest") != source_input_digest():
        errors.append("source/input digest is stale")
    if benchmark.get("sample_size", 0) < 1000:
        errors.append("fewer than 1,000 representative cache keys measured")
    counts = benchmark.get("counts", {})
    if counts.get("finite_obligations") != finite_obligation_count():
        errors.append("finite-obligation count disagrees with the current manifest")
    if counts.get("release_represented_executions") != represented_execution_count():
        errors.append("release execution count disagrees with the current manifest")
    measurement = benchmark.get("measurement", {})
    if measurement.get("failures"):
        errors.append(f"benchmark contains {len(measurement['failures'])} failure(s)")
    missing_modes = REQUIRED_RESPONSE_MODES - set(measurement.get("response_modes", ()))
    if missing_modes:
        errors.append(f"response modes not exercised: {sorted(missing_modes)}")
    targets = benchmark.get("targets", {})
    if not targets.get("release_projection_within_budget"):
        errors.append("projected release exceeds four hours on the reference runner")
    if not targets.get("shard_projection_within_budget"):
        errors.append("projected release shard exceeds 30 minutes")
    return ["obligation_benchmark_11: " + "; ".join(errors)] if errors else []


def _sentinel_findings() -> tuple[List[str], dict]:
    from tests.obligation_executor import (
        REFERENCE_WORKERS,
        execute_indices,
        pr_sentinel_indices,
        summarize_results,
    )

    indices = pr_sentinel_indices()
    results, elapsed = execute_indices(indices, workers=REFERENCE_WORKERS)
    summary = summarize_results(results, elapsed)
    findings = [
        f"obligation_execution_11: index={failure['cache_index']} "
        f"seed={failure['seed']} key={failure['obligation_key']} "
        f"{failure['exception_type']}: {failure['message']}"
        for failure in summary["failures"]
    ]
    missing_modes = REQUIRED_RESPONSE_MODES - set(summary["response_modes"])
    if missing_modes:
        findings.append(
            f"obligation_execution_11: PR sentinels did not execute response modes "
            f"{sorted(missing_modes)}"
        )
    return findings, summary


def validate_all() -> bool:
    findings, unreachable = collect_findings()
    routes = route_findings(unreachable)
    findings.extend(_benchmark_findings())
    sentinel_findings, sentinel_summary = _sentinel_findings()
    findings.extend(sentinel_findings)
    rejection_findings, rejection_summary = _rejection_findings()
    findings.extend(rejection_findings)

    from tests.obligation_executor import release_receipt_findings

    release_findings, release_summary = release_receipt_findings()
    findings.extend(f"obligation_release_shards_11: {finding}"
                    for finding in release_findings)
    if findings:
        for finding in findings:
            print(f"  FAIL {finding}")
        _print_routes(routes)
        return False

    from tests.obligation_manifest import BUDGET_PATH, write_budget

    budget = write_budget()
    counts = budget["counts"]
    execution = budget["execution_model"]
    print(f"  PASS obligation_derivations_agree: two independent traversals agree on "
          f"{counts['node_dna_formatter_pairs']} (node, DNA, formatter) pair(s) and "
          f"{counts['discrete_obligations']} discrete obligation(s); "
          f"{counts['continuous_class_crossings']} continuous class crossing(s)")
    _print_routes(routes)
    print(f"  PASS obligation_dimension_coverage_11: "
          f"{counts['discrete_obligations']} base x "
          f"{execution['student_interest_request']['multiplier']} interest requests x "
          f"{execution['experience']['multiplier']} experiences = "
          f"{execution['finite_obligations']} finite obligations; "
          f"{execution['release_represented_executions']} executions at "
          f"{execution['seeds_per_obligation']} seeds")
    print(f"  PASS obligation_execution_11: {sentinel_summary['cache_keys_completed']} "
          f"PR cache-key sentinels / {sentinel_summary['represented_executions']} "
          f"experience executions completed in {sentinel_summary['elapsed_seconds']:.3f}s")
    print(f"  PASS obligation_rejections_refused_11: {rejection_summary['rejections']} "
          f"FORMATTER_VARIANT_SUPPORT rejection(s) refused by production at "
          f"{rejection_summary['seeds']} seed(s) each")
    print("  PASS obligation_benchmark_11: 1,000 representative cache keys are current, "
          "failure-free, and project within the four-hour / 30-minute-shard budgets")
    print(f"  PASS obligation_release_shards_11: {release_summary['receipts']} current "
          f"shards cover {release_summary['cache_keys']} cache keys / "
          f"{release_summary['represented_executions']} executions with no overlap")
    print(f"       budget written to {BUDGET_PATH.relative_to(REPO_ROOT)}")
    return not routes


def _run_single(name: str, routes: Optional[List[str]] = None, integrity_only: bool = False) -> int:
    """Run one independent §11 direction for clean mutation controls.

    `routes` scopes the route-reachability findings to named registered routes (proof mode,
    owner ruling 53: the standing unreachable routes keep the unscoped baseline red).
    `integrity_only` reports no content finding at all, for a mutation that proves one of
    this direction's INTEGRITY checks on the whole tree. run_all never passes either.
    """
    if routes and name != "manifest":
        raise SystemExit("--routes is accepted only with --only manifest")
    route_lines: List[str] = []
    if name == "manifest":
        findings, unreachable = collect_findings()
        if routes:
            from backend.app.practice_gen.adapter import FORMATTER_ROUTES
            unknown = sorted(set(routes) - set(FORMATTER_ROUTES))
            if unknown:
                raise SystemExit(f"--routes names unregistered route(s) {unknown}: a scope that "
                                 f"names nothing would measure nothing")
            unreachable = [r for r in unreachable if r in routes]
        route_lines = [] if integrity_only else route_findings(unreachable)
    elif name == "benchmark":
        findings = _benchmark_findings()
    elif name == "sentinels":
        findings, _summary = _sentinel_findings()
    elif name == "rejections":
        findings, _summary = _rejection_findings()
    elif name == "release":
        from tests.obligation_executor import release_receipt_findings

        raw, _summary = release_receipt_findings()
        findings = [f"obligation_release_shards_11: {finding}" for finding in raw]
    else:  # pragma: no cover - argparse owns this boundary
        raise ValueError(f"unknown §11 check {name!r}")
    if findings or route_lines:
        for finding in findings:
            print(f"  FAIL {finding}")
        if route_lines:
            _print_routes(route_lines)
        return 1
    print(f"  PASS obligation_{name}_11")
    return 0


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="student-path obligation checks")
    parser.add_argument(
        "--only", choices=("manifest", "benchmark", "sentinels", "rejections", "release"),
        help="run one independent direction (used by mutation proofs)",
    )
    parser.add_argument("--routes", help="comma-separated registered routes to scope "
                        "obligation_routes_reachable to (with --only manifest; proof mode)")
    parser.add_argument("--integrity-only", action="store_true",
                        help="report integrity findings only (proof mode for an integrity check)")
    args = parser.parse_args()
    if args.only:
        return _run_single(args.only, args.routes.split(",") if args.routes else None,
                           args.integrity_only)
    return 0 if validate_all() else 1


if __name__ == "__main__":
    sys.exit(main())
