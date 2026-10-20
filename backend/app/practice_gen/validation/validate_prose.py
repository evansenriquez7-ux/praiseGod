"""
Practice Generation — Every Name the Contract Prose Cites Exists (owner rulings 62 and 63)

`contract_doc_matches_registry` holds the contract's `§` tokens to `CONTRACT_CHECKS`. It
never read the PROSE. Measured 2026-10-20: it passed with twelve backticked identifiers in
`docs/pgen_contract.md` -- mutation names, labels, a coverage family -- that occur in no
commit that ever touched `backend/` or `tests/`. A binding contract that cites a mutation
which never existed tells the next agent a check is proven when nothing proves it.

  contract_prose_identifiers_resolve   INTEGRITY. A backticked name in the contract that is
                                       in no current input file and in no commit under
                                       backend/ or tests/, or a backticked commit hash git
                                       cannot resolve.

WHICH TOKENS ARE READ (decided by measurement, 2026-10-21, on 936 distinct backtick spans)
------------------------------------------------------------------------------------------
Every maximal `[A-Za-z_][A-Za-z0-9_]*` run inside a backtick span is a candidate. It is READ
when it has the shape ruling 62 names -- a mutation name, a FINDING_CLASS label or a module
constant -- or a class name:

  * snake_case or UPPER_SNAKE: an underscore inside it (`grader_accepts_wrong_answer`,
    `UNPROVEN_ASSERTIONS`, `_ROW_ID`);
  * ALL CAPS, two characters or more (`ASSERTIONS`, `COMPATIBILITY`);
  * CamelCase: a capital, lower-case letters or digits, then another capital
    (`VisualSchemaRegistry`, `BalanceScale`).

A backtick span that is entirely 7-40 lower-case hex digits is read as a COMMIT HASH.

Measured 2026-10-21 before landing: 606 names and 1 hash read, 9 names absent from current
code -- 3 removed names history resolves, and 6 that never existed in any commit under
backend/ or tests/, each corrected in the contract or shown real (2 test FILE names, 1 field
in data/) before the gate landed. At landing: 633 names and 4 hashes, 4 names only in
history, 0 failures. Not read: plain lower-case words (`answer`, `paths`, `seed`),
which are English as often as code, and spans that are not identifier-like at all (quoted
strings, CLI flags, `(lc, formatter)`).

HOW A TOKEN RESOLVES (ruling 63)
--------------------------------
1. **Current code.** The name equals a whole identifier in the content or the path of a file
   under `mutation_proof.INPUT_ROOTS`, walked exactly as the proof digest walks them (so an
   uncommitted file counts, and `node_modules`/`__pycache__` do not). The two documents in
   `INPUT_FILES` are excluded: a contract cannot vouch for its own names. A FRAGMENT -- a
   name ending in `_` (a label family such as `stage_crashed_`) or starting `_` plus a digit
   (a suffix such as `_6D`) -- resolves as a substring of that text instead.
2. **History.** Otherwise `git log -S<name> -- backend tests` names at least one commit in
   which the WHOLE name (word-bounded, as in step 1) was added or removed: a name the
   contract records as removed is real. (This docstring names no removed name on
   purpose: being under an input root, it would make the name resolve as current code.)
3. **A commit hash** resolves when `git cat-file -e <hash>^{commit}` succeeds.

Only a name that never existed fails. git is required, and so is the FULL history: a shallow
clone or a git error is a named RuntimeError, never a pass, because a history lookup that
cannot run would report every removed name as invented, or every invented one as fine.

NAMED LIMITS (Scaling Mandate 6; also in the contract row)
----------------------------------------------------------
  1. **Prose without backticks is unchecked**, and so are the token shapes above that are
     not read (a plain lower-case word, an unbackticked hash).
  2. **A real name used wrongly passes.** The gate proves the name EXISTS, not that the
     sentence is true: a real mutation cited for the wrong label, or a real constant given
     the wrong value, reads as resolved.
  3. **History is permissive by design (ruling 63).** A name that once existed resolves
     forever, even where the contract describes it as live.
  4. **Any text under an input root vouches for a name**, comments and docstrings included,
     so a comment that quotes an invented name, or a fixture that copies the contract,
     makes it resolve. None does today: the four names above are in no current file.
  5. **A fragment resolves by substring**, so a fragment matches any identifier that
     contains it.
"""
from __future__ import annotations

import functools
import re
import subprocess
import sys
from pathlib import Path
from typing import List, Optional, Set, Tuple

from backend.app.practice_gen.validation import mutation_proof

ASSERTIONS = (
    "contract_prose_identifiers_resolve",   # a backticked contract name or hash that never existed
)

REPO_ROOT = Path(__file__).resolve().parents[4]
CONTRACT = REPO_ROOT / "docs" / "pgen_contract.md"
# Owner ruling 63: "git history under backend/tests".
HISTORY_PATHS = ("backend", "tests")

_SPAN = re.compile(r"`([^`\n]+)`")
_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_CAMEL = re.compile(r"^[A-Z][a-z0-9]+[A-Z][A-Za-z0-9]*$")
_HASH = re.compile(r"^[0-9a-f]{7,40}$")


def _is_read(token: str) -> bool:
    """The shapes ruling 62 names (see the module docstring)."""
    if "_" in token.strip("_"):
        return True
    if token.isupper() and len(token) >= 2:
        return True
    return bool(_CAMEL.match(token))


def _is_fragment(token: str) -> bool:
    return token.endswith("_") or bool(re.match(r"^_\d", token))


def cited_tokens(text: str) -> Tuple[Set[str], Set[str]]:
    """(names, commit hashes) the contract text cites in backticks."""
    names: Set[str] = set()
    hashes: Set[str] = set()
    for span in _SPAN.findall(text):
        if _HASH.match(span):
            hashes.add(span)
            continue
        for token in _IDENT.findall(span):
            if _is_read(token):
                names.add(token)
    return names, hashes


def code_corpus() -> Tuple[Set[str], str]:
    """
    (every identifier, all text) in the paths and contents of the input-root files.

    Read once per process per FILE-SET STATE: the key is every file's path, size and
    mtime_ns, so an edited, added or removed file reads afresh. Measured 2026-10-21: without
    it, tests/unit/test_stage_ledger.py + test_verdict.py went from 36 s to 191 s, because
    their stubbed run_all calls each re-read ~8 MB, and mutation commands run those files.
    """
    paths = [p for p in mutation_proof._iter_input_files()
             if p.relative_to(mutation_proof._REPO_ROOT).as_posix()
             not in mutation_proof.INPUT_FILES]
    key = []
    for p in paths:
        st = p.stat()
        key.append((p.as_posix(), st.st_size, st.st_mtime_ns))
    return _read_corpus(tuple(key))


@functools.lru_cache(maxsize=4)
def _read_corpus(key: Tuple[Tuple[str, int, int], ...]) -> Tuple[Set[str], str]:
    parts: List[str] = []
    for posix, _size, _mtime in key:
        path = Path(posix)
        parts.append(path.relative_to(mutation_proof._REPO_ROOT).as_posix())
        try:
            parts.append(path.read_text(encoding="utf-8"))
        except UnicodeDecodeError:
            # DISPOSITION: checked -- a file that is not UTF-8 text (today one: the ignored
            # SQLite file backend/app/ccmed.db) holds no source identifier to cite; its PATH
            # is still in the corpus above.
            continue
    text = "\n".join(parts)
    return set(_IDENT.findall(text)), text


def _git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=REPO_ROOT, capture_output=True, text=True)


@functools.lru_cache(maxsize=None)
def _require_full_history() -> None:
    proc = _git("rev-parse", "--is-shallow-repository")
    if proc.returncode != 0:
        raise RuntimeError(
            f"contract_prose_identifiers_resolve: git cannot read this repository "
            f"(`git rev-parse` exited {proc.returncode}: {proc.stderr.strip()}). Ruling 63 "
            f"resolves removed names through history, so the gate cannot run without it.")
    if proc.stdout.strip() == "true":
        raise RuntimeError(
            "contract_prose_identifiers_resolve: this is a SHALLOW clone, so `git log -S` "
            "cannot see every commit and a removed name would read as invented. Run "
            "`git fetch --unshallow` first.")


def _git_log(*args: str) -> Tuple[str, ...]:
    proc = _git("log", "--format=%h", *args)
    if proc.returncode != 0:
        raise RuntimeError(
            f"contract_prose_identifiers_resolve: `git log {' '.join(args)}` exited "
            f"{proc.returncode}: {proc.stderr.strip()}")
    return tuple(proc.stdout.split())


@functools.lru_cache(maxsize=None)
def history_commits(name: str) -> Tuple[str, ...]:
    """
    Commits under backend/ or tests/ whose diff adds or removes `name` (git log -S).

    WHOLE NAMES, as in current code. Plain `-S` matches a substring, so a fabricated prefix
    of a real name (one letter short of `_ROW_ID`) would read as removed-but-real. A non-fragment is
    therefore re-checked with a word-bounded `--pickaxe-regex` over the plain-`-S` commits
    only: measured 2026-10-21, the bounded regex over all history takes ~7 s a name, the two
    steps ~0.35 s. Names are `[A-Za-z0-9_]` runs, so they carry no regex metacharacter.
    """
    _require_full_history()
    commits = _git_log(f"-S{name}", "--", *HISTORY_PATHS)
    if not commits or _is_fragment(name):
        return commits
    bounded = f"(^|[^A-Za-z0-9_]){name}([^A-Za-z0-9_]|$)"
    return _git_log("--no-walk=unsorted", "--pickaxe-regex", f"-S{bounded}", *commits,
                    "--", *HISTORY_PATHS)


@functools.lru_cache(maxsize=None)
def commit_exists(rev: str) -> bool:
    _require_full_history()
    return _git("cat-file", "-e", f"{rev}^{{commit}}").returncode == 0


def contract_prose_failures(contract: Optional[Path] = None) -> Tuple[List[str], str]:
    """(one problem per name or hash that never existed, a one-line summary)."""
    path = Path(contract) if contract is not None else CONTRACT
    if not path.exists():
        raise FileNotFoundError(f"contract_prose_identifiers_resolve: {path} does not exist")
    names, hashes = cited_tokens(path.read_text(encoding="utf-8"))
    identifiers, text = code_corpus()

    in_code: List[str] = []
    in_history: List[str] = []
    problems: List[str] = []
    for name in sorted(names):
        if (name in text) if _is_fragment(name) else (name in identifiers):
            in_code.append(name)
        elif history_commits(name):
            in_history.append(name)
        else:
            problems.append(
                f"`{name}` is in no file under {', '.join(mutation_proof.INPUT_ROOTS)} and in "
                f"no commit under {'/ or '.join(HISTORY_PATHS)}/ (git log -S). A binding "
                f"contract may not cite a name that never existed (rulings 62-63): correct "
                f"it to the real name, or remove it.")
    for rev in sorted(hashes):
        if not commit_exists(rev):
            problems.append(
                f"`{rev}` reads as a commit hash, but git resolves no such commit. Correct "
                f"it, or remove it.")
    summary = (f"{len(names)} backticked name(s) and {len(hashes)} commit hash(es) in "
               f"{path.name} resolve: {len(in_code)} in current code, {len(in_history)} only "
               f"in history under backend/tests {in_history}")
    return problems, summary


def report(contract: Optional[Path] = None) -> List[str]:
    """Print the PASS/FAIL block run_all shows, and return the problems."""
    problems, summary = contract_prose_failures(contract)
    if problems:
        print(f"  FAIL contract_prose_identifiers_resolve ({len(problems)}):")
        for problem in problems:
            print(f"    - {problem}")
    else:
        print(f"  PASS contract_prose_identifiers_resolve: {summary}")
    return problems


def main() -> int:
    import argparse

    ap = argparse.ArgumentParser(description="rulings 62-63: every name the contract cites exists")
    ap.add_argument("--contract", help="a contract file other than docs/pgen_contract.md")
    args = ap.parse_args()
    return 1 if report(Path(args.contract) if args.contract else None) else 0


if __name__ == "__main__":
    sys.exit(main())
