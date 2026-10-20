"""
validate_prose (owner rulings 62-63): every backticked name or commit hash in the contract
exists in current code or in history. Each test names how the contract could lie without it.

PLANTED NAMES ARE BUILT BY CONCATENATION, never written whole. This file is under an input
root, so a name written here whole would resolve as current code and the test that plants it
would prove nothing. The same holds for the removed names the history tests use: written
whole, they would stop resolving through history on the live contract.
"""

from __future__ import annotations

import pytest

from backend.app.practice_gen.validation import validate_prose as vp

INVENTED_SNAKE = "never_" + "existed_prose_name"
INVENTED_CONST = "NEVER_" + "EXISTED_CONST"
INVENTED_CAMEL = "NeverExisted" + "ProseWidget"
REMOVED = "UNREACHABLE_" + "ROUTE_FLOOR"   # deleted in ce82b256 (owner ruling 53)


def _contract(tmp_path, text):
    path = tmp_path / "contract.md"
    path.write_text(text, encoding="utf-8")
    return path


def test_the_live_contract_resolves():
    """The control. If this fails, the contract cites a name that never existed."""
    problems, _ = vp.contract_prose_failures()
    assert problems == [], problems


@pytest.mark.parametrize("name", [INVENTED_SNAKE, INVENTED_CONST, INVENTED_CAMEL])
def test_a_name_that_never_existed_fails_by_name(tmp_path, name):
    identifiers, _ = vp.code_corpus()
    assert name not in identifiers  # the plant is not quoted whole anywhere
    problems, _ = vp.contract_prose_failures(_contract(tmp_path, f"proven by `{name}`."))
    assert len(problems) == 1 and f"`{name}`" in problems[0], problems


def test_a_name_inside_a_longer_span_is_read(tmp_path):
    """`validate_slots.<name>()` cites `<name>` as much as a bare span does."""
    problems, _ = vp.contract_prose_failures(
        _contract(tmp_path, f"`validate_slots.{INVENTED_SNAKE}()`"))
    assert any(INVENTED_SNAKE in p for p in problems), problems


def test_real_names_of_every_read_shape_resolve(tmp_path):
    text = ("`grader_accepts_wrong_answer`, `UNPROVEN_ASSERTIONS`, `ASSERTIONS`, "
            "`VisualSchemaRegistry.validate`, `_ROW_ID`, and the fragment `stage_crashed_`")
    problems, _ = vp.contract_prose_failures(_contract(tmp_path, text))
    assert problems == [], problems


def test_a_prefix_of_a_real_name_is_not_that_name(tmp_path):
    """Whole identifiers, not substrings: one letter short of a real constant is invented."""
    prefix = "UNPROVEN_" + "ASSERTION"
    identifiers, text = vp.code_corpus()
    assert prefix + "S" in identifiers and prefix in text and prefix not in identifiers
    problems, _ = vp.contract_prose_failures(_contract(tmp_path, f"`{prefix}`"))
    assert len(problems) == 1 and prefix in problems[0], problems


def test_plain_words_and_quoted_strings_are_not_read(tmp_path):
    """The named limit, held still: these shapes are outside the rule."""
    names, hashes = vp.cited_tokens("`answer`, `paths()`, `'sq cm'`, `--node-ids`, `seed`")
    assert names == set() and hashes == set()


def test_a_removed_name_resolves_through_history(tmp_path, monkeypatch):
    """Ruling 63. The corpus is emptied so the name can resolve ONLY through git log -S."""
    monkeypatch.setattr(vp, "code_corpus", lambda: (set(), ""))
    problems, summary = vp.contract_prose_failures(_contract(tmp_path, f"`{REMOVED}` is gone"))
    assert problems == [] and REMOVED in summary, (problems, summary)


def test_history_matches_whole_names_too(tmp_path, monkeypatch):
    """Plain -S is a substring search: a prefix of a removed name must still fail."""
    monkeypatch.setattr(vp, "code_corpus", lambda: (set(), ""))
    prefix = REMOVED[:-1]
    assert vp._git_log(f"-S{prefix}", "--", *vp.HISTORY_PATHS)  # substring alone would pass it
    problems, _ = vp.contract_prose_failures(_contract(tmp_path, f"`{prefix}`"))
    assert len(problems) == 1 and prefix in problems[0], problems


def test_a_commit_hash_git_cannot_resolve_fails(tmp_path):
    fake = "0" * 16
    problems, _ = vp.contract_prose_failures(_contract(tmp_path, f"landed in `{fake}`"))
    assert len(problems) == 1 and fake in problems[0], problems


def test_a_commit_hash_git_resolves_passes(tmp_path):
    problems, _ = vp.contract_prose_failures(_contract(tmp_path, "landed in `cffd5ab0`"))
    assert problems == [], problems


def test_a_shallow_history_is_a_named_failure_not_a_pass(tmp_path, monkeypatch):
    """A history lookup that cannot see every commit must not decide anything."""
    import subprocess

    vp._require_full_history.cache_clear()
    vp.history_commits.cache_clear()
    real = vp._git

    def shallow(*args):
        if args[:2] == ("rev-parse", "--is-shallow-repository"):
            return subprocess.CompletedProcess(args, 0, stdout="true\n", stderr="")
        return real(*args)

    monkeypatch.setattr(vp, "_git", shallow)
    monkeypatch.setattr(vp, "code_corpus", lambda: (set(), ""))
    try:
        with pytest.raises(RuntimeError, match="SHALLOW"):
            vp.contract_prose_failures(_contract(tmp_path, f"`{REMOVED}`"))
    finally:
        vp._require_full_history.cache_clear()
        vp.history_commits.cache_clear()


def test_a_missing_contract_is_loud(tmp_path):
    with pytest.raises(FileNotFoundError):
        vp.contract_prose_failures(tmp_path / "absent.md")
