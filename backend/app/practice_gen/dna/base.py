"""
Practice Generation — DNA Base Definitions

All dataclasses, enums, and shared utilities for the DNA layer.

Sources:
  - DimensionSpec, log_interpolate, DIFFICULTY_LEVEL_MAP:
      refactored from difficulty_dimensions.py + matatag_dimensions.py
  - DNA, QuestionContext, ErrorPattern, Spine, VocabGated:
      new, per practice_gen_strategy.md architecture

DNA types:
  "formula"     — SymPy-computable answer. Standard type.
  "visual_read" — Answer from generated visual state. Correctness by construction.
  "static_bank" — Categorical answer. Hand-authored item pool.
  "algorithmic" — Procedurally generated answer. Param generator returns 'answer' key.

"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple


# ═══════════════════════════════════════════════════════════════════════════════
# DIFFICULTY SCALE
# ═══════════════════════════════════════════════════════════════════════════════

DIFFICULTY_LEVEL_MAP: Dict[int, float] = {
    1: 0.2,   # Easy
    2: 0.5,   # Medium
    3: 0.8,   # Hard
    4: 1.1,   # Advanced — bridge zone (toward next competency)
}


def log_interpolate(min_val: float, max_val: float, t: float) -> float:
    """
    Logarithmic interpolation between min_val and max_val at position t.

    Produces slow growth at low t, accelerating toward max.
    Ideal for numeric ranges where early difficulties stay comfortable.

    Examples:
        log_interpolate(1, 1000, 0.0)  → 1
        log_interpolate(1, 1000, 0.5)  → ~31.6
        log_interpolate(1, 1000, 1.0)  → 1000
    """
    if min_val <= 0 or max_val <= 0:
        return min_val + t * (max_val - min_val)
    return min_val * math.pow(max_val / min_val, t)


def linear_interpolate(min_val: float, max_val: float, t: float) -> float:
    """Linear interpolation between min_val and max_val at position t."""
    return min_val + t * (max_val - min_val)


def interpolate(min_val: float, max_val: float, t: float, scale_type: str = "auto") -> float:
    """
    Interpolate between min_val and max_val using the given scale type.

    scale_type:
        "linear" — linear interpolation
        "log"    — logarithmic interpolation
        "auto"   — log if max/min >= 10 and both positive, else linear
    """
    if scale_type == "log":
        return log_interpolate(min_val, max_val, t)
    if scale_type == "auto":
        if min_val > 0 and max_val > 0 and max_val / min_val >= 10:
            return log_interpolate(min_val, max_val, t)
    return linear_interpolate(min_val, max_val, t)


# ═══════════════════════════════════════════════════════════════════════════════
# DIMENSION SPEC
# Refactored from difficulty_dimensions.py and matatag_dimensions.py.
# Single definition used by both formula and visual_read DNA types.
# ═══════════════════════════════════════════════════════════════════════════════

@dataclass
class DimensionSpec:
    """
    Specification for a single difficulty dimension.

    Defines how a dimension scales from easy (0.0) to hard (1.0+).
    The bridge zone (> 1.0) allows a student near mastery to preview
    the next competency's difficulty range.
    """
    name: str
    value_type: str                     # "float" | "int" | "bool" | "choice"
    default_min: Any                    # Value at difficulty 0.0
    default_max: Any                    # Value at difficulty 1.0
    constraint_name: Optional[str]      # Key in extract_constraints() output that overrides default
    extrapolate: bool                   # Can exceed default_max in bridge zone?
    description: str
    scale_type: str = "auto"            # "linear" | "log" | "auto"
    choices: Optional[List] = None      # For value_type="choice" — ordered list easy→hard

    def value_at(self, t: float, override_min: Any = None, override_max: Any = None) -> Any:
        """
        Compute the dimension value at difficulty scalar t.

        If override_min/override_max are provided (from curriculum constraints),
        they replace default_min/default_max.
        """
        lo = override_min if override_min is not None else self.default_min
        hi = override_max if override_max is not None else self.default_max

        if not self.extrapolate:
            t = min(t, 1.0)

        if self.value_type == "choice" and self.choices:
            idx = interpolate(0, len(self.choices) - 1, t, self.scale_type)
            idx = max(0, min(len(self.choices) - 1, round(idx)))
            return self.choices[idx]

        raw = interpolate(float(lo), float(hi), t, self.scale_type)

        if self.value_type == "int":
            return max(int(lo), min(int(hi) if not self.extrapolate else int(raw * 2), round(raw)))
        if self.value_type == "bool":
            return raw >= 0.5
        return raw


# ═══════════════════════════════════════════════════════════════════════════════
# ERROR PATTERN
# Maps to a specific student misconception. Used as MCQ distractors.
# ═══════════════════════════════════════════════════════════════════════════════

@dataclass
class ErrorPattern:
    """
    A pedagogically meaningful wrong answer.

    formula:          SymPy expression producing the distractor value.
                      Use the same parameter names as the DNA's answer_formula.
    required_concept: Concept that must be in node.cumulative_concepts for this
                      distractor to be offered. Prevents offering distractors that
                      presuppose knowledge the student hasn't received.
    label:            Short identifier for analytics (e.g. "off_by_one_high").
    description:      Human-readable explanation of the mistake.
    """
    formula: str
    required_concept: str
    label: str
    description: str = ""


# ═══════════════════════════════════════════════════════════════════════════════
# SPINE
# Narrative template for interest wrapping. DNA-agnostic.
# ═══════════════════════════════════════════════════════════════════════════════

@dataclass
class Spine:
    """
    A reusable story template with named slots.

    Slots are filled from the student's interest theme in interest_bank.json.
    Eligibility is gated on three independent conditions:
      1. required_concepts ⊆ node.cumulative_concepts  (math gate)
      2. grade_band[0] <= student_grade <= grade_band[1]  (language gate)
      3. required_vocab ⊆ node.cumulative_vocab  (vocabulary gate — for
         templates that name a formal math term, e.g. "difference", which
         can lag behind the underlying operation being practiced)

    blank_target: which slot in the template holds the unknown value.
                  Must match a key in the QuestionContext.values dict.
    """
    id: str
    template: str
    required_concepts: Set[str]
    blank_target: str
    grade_band: Tuple[int, int]
    required_vocab: Set[str] = field(default_factory=set)

    def is_eligible(self, cumulative_concepts: Set[str], grade: int, cumulative_vocab: Set[str]) -> bool:
        return (
            self.required_concepts.issubset(cumulative_concepts)
            and self.grade_band[0] <= grade <= self.grade_band[1]
            and self.required_vocab.issubset(cumulative_vocab)
        )

    def render(self, slots: Dict[str, Any], values: Dict[str, Any], src: Tuple[str, ...] = ()) -> str:
        """
        Fill template with interest slots and numeric values.

        Handles singular/plural automatically:
        - If {objects} is used after a number, it becomes singular when the number is 1
        - E.g., "1 basketballs" -> "1 basketball", "1 water bottles" -> "1 water bottle"
        - "There are 1" -> "There is 1", "1 more steps" -> "1 more step"

        The text is produced by `render_spine_text`, the ONE copy of the fill-and-inflect
        rule, and recorded as a structured fill (owner rulings 28 and 33; batch H3-R2) whose
        renderer §14 replays by name. Interest slots carry the pool `get_interest_slots`
        draws from; a value the DNA generated carries `value:<key>`. The inflection rule
        lives at module level as `to_singular_phrase`, and the article rule as
        `indefinite_article`, so §1J judges the final text with the SAME rules.
        """
        import string

        from backend.app.practice_gen.generators.interest import SLOT_DOMAINS
        from backend.app.practice_gen.slots import S, record

        slots_clean = dict(slots)
        if slots_clean.get("objects") in ("baskets", "basket") and "basket" in self.template:
            slots_clean["objects"] = "figs"
        ctx = {**slots_clean, **values}
        used = list(dict.fromkeys(f for _, f, _, _ in string.Formatter().parse(self.template) if f))
        fmt = {k: ctx[k] for k in used}       # KeyError for a missing key, as format() raised
        # The interest phrases the inflection singularises after "1" (the raw slots, as before).
        inflect = {f"inflect_{k}": str(slots[k]) for k in _SPINE_INFLECT_KEYS if k in slots and slots[k]}
        text = render_spine_text(self.template, **fmt, **inflect)

        def _slot(name: str, value: Any) -> S:
            key = name[len("inflect_"):] if name.startswith("inflect_") else name
            if not name.startswith("inflect_") and key in values:
                return S(value, f"value:{key}")
            return S(value, SLOT_DOMAINS.get(key))
        return record(self.template, text,
                      {k: _slot(k, v) for k, v in list(fmt.items()) + list(inflect.items())},
                      renderer="spine", renderer_ref=self.id, _src=src)


_SPINE_INFLECT_KEYS = ("objects", "item1", "item2", "item")
_SPINE_ARTICLE = None   # compiled on first use


def render_spine_text(template: str, **values: Any) -> str:
    """
    A spine's text from its template and slot values: the ONE copy of the rule, called by
    `Spine.render` and replayed by §14 under the renderer name "spine".

    1. Every "a {slot}" / "A {slot}" takes the article the slot's value needs
       (`indefinite_article`, owner ruling 40: "an art fair", "an acrylic standee").
    2. `template.format(**values)`.
    3. Agreement after "1": each `inflect_<key>` phrase (the interest slot as drawn) and any
       plain "1 <word>s" are singularised, and "There are 1" / "There were 1" /
       "1 more steps" are corrected.
    """
    import re

    global _SPINE_ARTICLE
    if _SPINE_ARTICLE is None:
        _SPINE_ARTICLE = re.compile(r"(?<![\w'’-])(a|an|A|An) \{(\w+)\}")
    inflect = {k[len("inflect_"):]: values.pop(k) for k in list(values) if k.startswith("inflect_")}

    def _article(m: "re.Match") -> str:
        art = indefinite_article(str(values[m.group(2)]))
        if m.group(1)[0].isupper():
            art = art.capitalize()
        return f"{art} {{{m.group(2)}}}"

    result = _SPINE_ARTICLE.sub(_article, template).format(**values)

    # 1. Singularize full slot phrases when preceded by 1 or 1 more
    for slot_key in _SPINE_INFLECT_KEYS:
        if inflect.get(slot_key):
            plural_str = str(inflect[slot_key])
            sing_str = to_singular_phrase(plural_str)
            if sing_str != plural_str:
                result = re.sub(
                    rf"\b(1)\s+{re.escape(plural_str)}\b",
                    rf"1 {sing_str}",
                    result,
                )

    # 1b. A slot the interest bank declares SINGULAR (item1/item2/item) takes its plural
    # after any count other than 1: "collected 185 headband" -> "185 headbands".
    for slot_key in ("item1", "item2", "item"):
        phrase = str(inflect.get(slot_key) or "")
        if phrase and to_singular_phrase(phrase) == phrase:
            plural = to_plural_phrase(phrase)
            result = re.sub(
                rf"\b(\d+)\s+{re.escape(phrase)}\b",
                lambda m, plural=plural: m.group(0) if m.group(1) == "1" else f"{m.group(1)} {plural}",
                result,
            )

    # 2. Match patterns like "1 basketballs", "1 apples", etc.
    def _singularize_word(match):
        word = match.group(2)
        sing = to_singular_phrase(word)
        return f"1 {sing}"

    result = re.sub(r'\b(1)\s+(\w+s)\b', _singularize_word, result)

    # 3. Fix English agreement for existence copulas and step counts
    result = re.sub(r'\bThere are 1\b', 'There is 1', result)
    result = re.sub(r'\bThere were 1\b', 'There was 1', result)
    result = re.sub(r'\b1 more steps\b', '1 more step', result)

    return result


# ═══════════════════════════════════════════════════════════════════════════════
# VOCAB GATED FRAGMENT
# A text fragment that is only inserted when required vocab is known.
# ═══════════════════════════════════════════════════════════════════════════════

@dataclass
class VocabGated:
    """
    A mathematical term fragment gated behind vocab knowledge.

    preferred:    Text used when requires_vocab is in node.cumulative_vocab.
    fallback:     Plain-language equivalent used before the term is introduced.

    Example:
        VocabGated(
            requires_vocab="sum",
            preferred="the sum is",
            fallback="the answer is",
        )
    """
    requires_vocab: str
    preferred: str
    fallback: str

    def resolve(self, cumulative_vocab: Set[str]) -> str:
        # Recorded as a structured slot (H3, owner ruling 28): the term is one of this
        # object's own two choices. Identical string either way.
        from backend.app.practice_gen.slots import G, S, fill
        term = self.preferred if self.requires_vocab in cumulative_vocab else self.fallback
        return fill("{term}", term=S(term, G((self.preferred, self.fallback),
                                             f"VocabGated(requires_vocab={self.requires_vocab!r})", self.requires_vocab)))


# ═══════════════════════════════════════════════════════════════════════════════
# DNA
# Core specification of a mathematical concept.
# ═══════════════════════════════════════════════════════════════════════════════

# ─────────────────────────────────────────────────────────────────────────────
# Shared inflection. ONE copy, used by `DNA.render` when it fills a template and by
# `validate_language` (§1J) when it lints the final rendered student text.
#
# Why it is shared rather than restated: `DNA.render` singularises "1 <plural>" as it
# builds a stem, but a formatter that composes its own text -- an error-detect item
# quoting a worked solution, a number-line stem naming a jump -- never passes through
# that path, and three such stems were reaching pupils ("jump back 1 units", "move back
# 1 steps", "Taking away 1 cookies"). The lint must ask the generator's own rule what the
# right form is; a second implementation would drift and then argue.
# ─────────────────────────────────────────────────────────────────────────────

_SINGULAR_IRREGULARS = {
    "loaves": "loaf",
    "paintbrushes": "paintbrush",
    "canvases": "canvas",
    "matches": "match",
    "boxes": "box",
    "cherries": "cherry",
    "glasses": "glass",
    "steps": "step",
    "feet": "foot",
    "leaves": "leaf",
    "cookies": "cookie",
    "brownies": "brownie",
    "smoothies": "smoothie",
}


# ─────────────────────────────────────────────────────────────────────────────
# Indefinite article. ONE copy (owner ruling 40, 2026-10-11): every template that writes
# "a"/"A" before a slot asks this, and §1J's article check judges the rendered text with the
# SAME function, so the generator and the harness cannot disagree about the rule.
#
# The article follows the SOUND of the next word, not its first letter. A vowel letter that
# is sounded as a consonant takes "a" ("a university", "a ukulele", "a one-peso coin"); a
# silent "h" takes "an" ("an hour"); an all-capitals initialism is read letter by letter
# ("a USB drive", "an MRT station"); a numeral is read as its spoken number ("an 8", "an 11",
# "an 18", "an 80", "an 800", "an 8,000"). "ukay-ukay" is pronounced with the Filipino /u/,
# so it takes "an" (owner ruling 40). A word this table does not know is judged by its letter.
_CONSONANT_SOUND_PREFIXES = (
    "uni", "use", "usu", "uku", "ura", "ure", "uri", "uro", "uti", "ufo", "eu", "ewe",
    "one", "once",
)
_VOWEL_SOUND_PREFIXES = ("hour", "honest", "honor", "honour", "heir")
_VOWEL_SOUND_LETTERS = set("aefhilmnorsx")   # letter NAMES that start with a vowel sound


def _number_takes_an(n: int) -> bool:
    """True when the spoken number begins with a vowel sound ("eight", "eleven", "eighteen", "eighty")."""
    while n >= 1000:
        n //= 1000
    if n >= 100:
        return n // 100 == 8
    return n in (8, 11, 18) or 80 <= n <= 89


def indefinite_article(word: str) -> str:
    """'a' or 'an' for the word (or phrase) that follows it, decided by sound."""
    token = word.strip().lstrip("'\"‘“(")
    if not token:
        raise ValueError("indefinite_article: no word to agree with")
    if token[0].isdigit():
        digits = ""
        for ch in token:
            if ch.isdigit():
                digits += ch
            elif ch == "," and digits:
                continue
            else:
                break
        return "an" if _number_takes_an(int(digits)) else "a"
    first = token.split()[0].strip(".,;:!?'\"’”)")
    letters = "".join(ch for ch in first if ch.isalpha())
    if (len(letters) >= 2 and letters.isupper()) or len(first) == 1:
        # An initialism, or a lone letter ("an x", "a B"): read by its letter names.
        return "an" if letters[:1].lower() in _VOWEL_SOUND_LETTERS else "a"
    low = first.lower()
    if low.startswith(_CONSONANT_SOUND_PREFIXES):
        return "a"
    if low.startswith(_VOWEL_SOUND_PREFIXES):
        return "an"
    return "an" if low[:1] in "aeiou" else "a"


def with_article(phrase: str, capitalize: bool = False) -> str:
    """`phrase` preceded by its indefinite article ("an art fair"); `capitalize` for a sentence start."""
    art = indefinite_article(phrase)
    return f"{art.capitalize() if capitalize else art} {phrase}"


def count_noun(count: Any, plural: str) -> str:
    """
    The count noun to write after `count`. Singular when the count is exactly 1.

    The one call every stem-composing site makes, so that agreement is decided by the
    same rule `Spine.render` uses on templated text. A site that interpolates a count and
    a noun with an f-string and does NOT call this is what §1J
    (`validate_language.count_noun_agreement_1J`) exists to catch -- "jump back 1 units"
    reached pupils for exactly that reason.

    A non-integer count (a blank placeholder, a fraction) leaves the plural alone: the
    quantity is unknown or is not one, and "___ cookies" is the right thing to print.
    """
    return to_singular_phrase(plural) if count == 1 else plural


# The number-as-count-noun register: "5 threes" beside "5 groups of 3". MATATAG names both
# forms explicitly -- mat_g2_na_q3_0's competency quotes "'5 groups of 3' AND '5 threes'" --
# so this register is curriculum, not decoration.
#
# It lives here, ONCE, because five stem-composing sites and one DNA all need it. It was
# previously copy-pasted into all six, and the copies disagreed with the DNA the moment the
# register went live: `1 threes` reached pupils on mat_g2_na_q3_0 because the f-strings
# interpolating it never called `count_noun`. Measured 2026-09-19 at 8 §1J findings over 7
# seeds, on a check that had been green at 0 findings / 9,060 samples the day before.
_NUMBER_GROUP_NAMES: Dict[int, str] = {
    1: "ones", 2: "twos", 3: "threes", 4: "fours", 5: "fives",
    6: "sixes", 7: "sevens", 8: "eights", 9: "nines", 10: "tens",
}


def number_group_name(value: Any, count: Any) -> str:
    """
    The count-noun name of `value` as a group size: "threes" in "5 threes", but "three" in
    "1 three".

    Agreement is decided by `count_noun`, the same rule every other stem-composing site
    uses and the same one `validate_language` imports, so §1J cannot disagree with this
    function by construction. Call THIS rather than interpolating a bare plural -- that is
    the exact mistake the register shipped with.

    A value outside the named register falls back to "<value>s", which is what each of the
    six copies did before they were consolidated.
    """
    return count_noun(count, _NUMBER_GROUP_NAMES.get(value, f"{value}s"))


# Endings that mark a word as ALREADY singular even though it ends in `s`. Without them
# the bare "strip the final s" rule mangles the noun it is asked to leave alone: measured
# 2026-09-12, `1 hibiscus` came back `1 hibiscu`, and `hibiscuses` came back `hibiscuse`.
# Both were live -- the emoji item bank names a hibiscus -- and both would have been
# produced by `Spine.render` on any templated stem carrying that noun.
_ALREADY_SINGULAR_ENDINGS = ("us", "is", "ss", "ous")


def to_singular_phrase(phrase: str) -> str:
    """
    The singular of a count-noun phrase. Returns `phrase` unchanged when already singular.

    Operates on the head word: the last word normally, the first when the phrase has the
    shape "<head> of <something>" ("boxes of crayons" -> "box of crayons").
    """
    if not phrase:
        return phrase
    words = phrase.split()
    target_idx = _head_index(words)
    word = words[target_idx]
    if word in _SINGULAR_IRREGULARS:
        sing = _SINGULAR_IRREGULARS[word]
    elif word.endswith(("shes", "ches", "xes", "zes", "sses")):
        sing = word[:-2]
    elif word.endswith("ies") and len(word) > 3 and word[-4] not in "aeiou":
        sing = word[:-3] + "y"
    elif word.endswith(_ALREADY_SINGULAR_ENDINGS):
        sing = word                      # hibiscus, axis, glass -- already singular
    elif word.endswith("ses"):
        sing = word[:-2]                 # hibiscuses -> hibiscus, buses -> bus
    elif word.endswith("s"):
        sing = word[:-1]
    else:
        sing = word
    words[target_idx] = sing
    return " ".join(words)


def _head_index(words: List[str]) -> int:
    """
    The head word of a count-noun phrase: the word before the first "of" ("boxes of
    crayons", "small units of length"), else the last word that is not a parenthesised
    abbreviation ("meters (m)" -> "meters"). The trailing-abbreviation case was read as the
    head until 2026-10-21, so count_noun(1, "meters (m)") could not singularise and the
    length hints counted with the singular label instead: "So 14 meter (m) is about 15
    meter (m)" on 389 renders (§1J count_noun_singular_after_many_1J).
    """
    if "of" in words[1:-1]:
        return words.index("of", 1) - 1
    idx = len(words) - 1
    while idx > 0 and words[idx].startswith("(") and words[idx].endswith(")"):
        idx -= 1
    return idx


_PLURAL_IRREGULARS = {sing: plur for plur, sing in _SINGULAR_IRREGULARS.items()}


def to_plural_phrase(phrase: str) -> str:
    """
    The plural of a count-noun phrase whose head word is singular; the inverse of
    `to_singular_phrase`, on the same head word. The interest bank declares `item1` and
    `item2` SINGULAR ("headband", "prayer journal"), so a spine that counts them needs the
    plural: "collected 401 prayer journal" reached pupils on mat_g2_na_q2_2 and
    mat_g3_na_q2_3 (§1J). The bank is left as written; the renderer inflects.
    """
    if not phrase:
        return phrase
    words = phrase.split()
    idx = _head_index(words)
    word = words[idx]
    if word in _PLURAL_IRREGULARS:
        plural = _PLURAL_IRREGULARS[word]
    elif word.endswith(("s", "sh", "ch", "x", "z")):
        plural = word + "es"
    elif word.endswith("y") and len(word) > 1 and word[-2] not in "aeiou":
        plural = word[:-1] + "ies"
    else:
        plural = word + "s"
    words[idx] = plural
    return " ".join(words)



@dataclass
class DNA:
    """
    Specification of a mathematical concept for practice generation.

    dna_type:
        "formula"     — answer_formula is a SymPy expression.
        "visual_read" — answer is derived from visual_params; answer_formula is None.
        "static_bank" — problems are hand-authored; generation samples from item pool.

    param_bounds:
        Dict keyed by grade string ("g1", "g2", "g3") mapping parameter names
        to (min, max) tuples. Used by the rejection sampler.
        Example: {"g1": {"a": (1, 9), "b": (1, 9), "max_result": 20}}

    difficulty_axes:
        Dict mapping axis name → ordered list of levels, simplest first.
        Axes are DNA-specific and independent of each other.
        Example: {"regrouping": ["none", "ones", "tens", "double"]}

    compatible_formatters:
        List of formatter names this DNA can use.

    requires_context:
        True  → generator selects a story spine and fills interest slots.
        False → pure symbolic formulation ("What is 23 + 45?"). No spine.

    visual_home:
        The natural visual representation for this concept, if any.
        Must match a visual formatter name.
    """
    concept: str
    dna_type: str                                   # "formula" | "visual_read" | "static_bank"
    answer_formula: Optional[str]                   # SymPy expression; None for visual_read/static_bank
    param_bounds: Dict[str, Dict[str, Tuple]]       # {"g1": {"a": (1,9), ...}}
    error_patterns: List[ErrorPattern]
    compatible_formatters: List[str]
    requires_context: bool
    visual_home: Optional[str]
    difficulty_axes: Dict[str, List[str]]           # axis_name → [level0, level1, ...]

    # Derived at registration (populated by registry.py)
    node_ids: List[str] = field(default_factory=list)

    # Composite scope sentinels (owner ruling 67): {axis: {sentinel: members}}.
    # registry.py binds some competency scopes as ONE sentinel that the DNA expands
    # per seed ('models_strategies' -> 'counting_up' or 'putting_together'). The
    # members are declared here once; `members` may be a callable taking the grade
    # when the expansion is grade-gated. The DNA's own resolution reads this table,
    # and so does the orchestrator's explicit-formatter path, which narrows a
    # sentinel to the members the formatter supports. Before this, that path
    # compared the sentinel literally against the formatter's supported values,
    # refused, and 30 (lc, formatter) pairs the student path served were never
    # advertised (§2C formatters_served_are_advertised).
    scope_members: Dict[str, Dict[str, Any]] = field(default_factory=dict)

    def expand_scope(self, axis: str, value: Any, grade: int) -> Optional[List[str]]:
        """The members a sentinel `value` of `axis` expands to at `grade`, or None
        when `value` is not a sentinel this DNA declares."""
        if not isinstance(value, str):
            return None
        members = self.scope_members.get(axis, {}).get(value)
        if members is None:
            return None
        if callable(members):
            members = members(grade)
        return list(members)

    def param_bounds_for_grade(self, grade: int) -> Dict[str, Tuple]:
        """Return param_bounds for grade, falling back to nearest defined grade."""
        key = f"g{grade}"
        if key in self.param_bounds:
            return self.param_bounds[key]
        # Fall back to nearest lower grade
        for g in range(grade - 1, 0, -1):
            k = f"g{g}"
            if k in self.param_bounds:
                return self.param_bounds[k]
        # Fall back to highest defined grade
        return next(iter(self.param_bounds.values()))

    def axis_level_index(self, axis: str, level: str) -> int:
        """Return the index of a level within an axis (0 = easiest)."""
        levels = self.difficulty_axes.get(axis, [])
        return levels.index(level) if level in levels else 0

    def axis_scalar(self, axis: str, level: str) -> float:
        """Return a 0.0–1.0 scalar for a given axis level."""
        levels = self.difficulty_axes.get(axis, [])
        if not levels or len(levels) == 1:
            return 0.5
        idx = self.axis_level_index(axis, level)
        return idx / (len(levels) - 1)


from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# ═══════════════════════════════════════════════════════════════════════════════
# QUESTION CONTEXT
# Format-agnostic intermediate object produced by the Context Generator.
# Consumed by all formatters and experience wrappers.
# ═══════════════════════════════════════════════════════════════════════════════

class QuestionContext(BaseModel):
    """
    Format-agnostic intermediate produced by the context generator.

    Everything any formatter or experience wrapper might need is here.
    Formatters only consume — they never modify this object.
    """
    # ── Mathematical content ──────────────────────────────────────────────────
    values: Dict[str, Any]          # {"a": 5, "b": 3, "result": 8}
    correct_answer: Any             # 8
    distractors: List[Any]          # [7, 9, 2]  — from filtered error patterns
    distractors_provenance: Dict[Any, str] = Field(default_factory=dict)  # maps value -> error pattern label
    answer_formula: Optional[str]   # "a + b"    — for SymPy validation record

    # ── Language content ──────────────────────────────────────────────────────
    question_text: str              # Full rendered question sentence
    question_text_with_blank: str   # Version with answer replaced by ___
    blank_target: str               # Which value is the blank ("result")
    hints: List[str]                # Step-by-step worked solution
    competency_text: str            # The learning competency from knowledge graph
    cumulative_vocab: List[str]     # Terms the student has been introduced to (for formatter-level VocabGated text)

    # ── Visual content (None if DNA has no visual_home) ───────────────────────
    visual_type: Optional[str]      # "NumberLine"
    visual_params: Optional[Dict]   # {"start": 0, "hop_from": 5, "hop_by": 3}

    # ── Metadata ──────────────────────────────────────────────────────────────
    node_id: str                    # MATATAG node: "mat_g1_na_q1_7"
    grade: int
    seed: int
    interest_theme: Optional[str]   # Which interest was applied
    interest_cue: Optional[str] = None  # Short fallback when a formatter drops themed prose
    interest_visible_terms: List[str] = Field(default_factory=list)
    spine_id: Optional[str]         # Which story spine was used

    # ── Difficulty ────────────────────────────────────────────────────────────
    difficulty_profile: Optional[Dict[str, Any]]  # {"regrouping": "ones", ...}
    difficulty_axes_served: Dict[str, Any]         # Actual axes produced (logged to student model)

    # ── DNA reference ─────────────────────────────────────────────────────────
    dna_concept: str                # "addition"
    dna_type: str                   # "formula" | "visual_read" | "static_bank"

    @model_validator(mode='after')
    def validate_context(self) -> 'QuestionContext':
        if self.correct_answer is None:
            raise ValueError(f"Strict Output Schema Violation: DNA generator for '{self.dna_concept}' produced correct_answer=None. Please fix the DNA generator to output a valid 'correct_answer' or correct 'blank_target'.")
        if "___" not in self.question_text_with_blank and self.dna_concept not in ("number_reading", "counting"):
            # Warn or fail fast if the question doesn't have a blank and should.
            pass
        return self


# ═══════════════════════════════════════════════════════════════════════════════
# FORMATTED PROBLEM
# Final output of the pipeline. What the API and frontend consume.
# ═══════════════════════════════════════════════════════════════════════════════

class FormattedProblem(BaseModel):
    """
    Final output of the practice generation pipeline.

    Produced by a formatter operating on a QuestionContext,
    then optionally wrapped by an experience wrapper.

    extra="forbid": this is the strict response schema (pgen_contract.md
    "Response payload matches strict schema"). Any formatter that starts
    emitting an undeclared field must fail loudly at construction time,
    not silently pass an inconsistent payload downstream.
    """
    model_config = ConfigDict(extra="forbid")

    # ── Identity ──────────────────────────────────────────────────────────────
    problem_id: str                 # "{node_id}_{seed}"
    node_id: str
    competency_text: str
    grade: int
    seed: int

    # ── Content ───────────────────────────────────────────────────────────────
    question_text: str
    correct_answer: Any
    distractors: List[Any]
    distractors_provenance: Dict[str, str] = Field(default_factory=dict)
    hints: List[str]

    # ── Format ────────────────────────────────────────────────────────────────
    format: str                     # "mcq"|"cloze"|"numeric_input"|"ordering"|"true_false"|"error_detect"
    format_data: Dict[str, Any]     # Format-specific fields (e.g. shuffled options for MCQ)

    # ── Visual (None if textual) ──────────────────────────────────────────────
    is_visual: bool
    visual_type: Optional[str]
    visual_params: Optional[Dict]
    interaction_mode: Optional[str]     # "read" | "set"
    answer_collection: Optional[str]    # "mcq" | "fill_in_blank" | "drag" | "numeric_input"

    # ── Difficulty ────────────────────────────────────────────────────────────
    difficulty_profile: Dict[str, Any]
    difficulty_axes_served: Dict[str, Any]

    # ── Personalization ───────────────────────────────────────────────────────
    experience: str                 # "standard"|"hint_gated"|"mastery_drill"|"scaffolded"
    experience_config: Optional[Dict]
    interest_theme: Optional[str]
    spine_id: Optional[str]

    # ── DNA annotation ────────────────────────────────────────────────────────
    # The DNA concept that was actually chosen for this problem. Set by
    # the orchestrator after picking the DNA. Required for the auditor's
    # per-DNA content checks (e.g. the "Fractions DNA concept overridden"
    # check needs to know which DNA produced the stem).
    @model_validator(mode='after')
    def _derive_is_visual(self) -> 'FormattedProblem':
        """
        `is_visual` is DERIVED, never asserted by a formatter.

        It answers one question -- "does this problem carry a picture?" -- and the
        only honest source for that is whether a payload exists. `visual_type` answers
        a different question: which visual family the NODE belongs to. A node can be a
        Calendar node and still serve "What month comes after August?" as plain text.

        Why derive rather than check
        ----------------------------
        Twenty formatters each set this field, and they did not agree. Nineteen used
        `bool(ctx.visual_params)`; fmt_true_false.py used `ctx.visual_type is not None`
        -- the node's category, not this problem's payload. That formatter would ship
        is_visual=True with visual_params=None, and QuestionRenderer.jsx gates the
        visual branch on is_visual alone, so the student would get an empty visual
        where the text question should be.

        No node hits it today (measured: 0 mismatches over 755 samples), which is
        exactly why it is worth closing now -- Scaling Mandate #5. Deriving it here
        makes the disagreement unrepresentable rather than merely detectable, so a
        grade 4-10 formatter cannot reintroduce it however it sets the field.

        Enforced by validate_matrix; planted by the `is_visual_lies` mutation.
        """
        object.__setattr__(self, "is_visual", bool(self.visual_params))
        return self

    dna_name: Optional[str] = None
    # Which formatter actually produced this problem. `format` holds the ROUTE name
    # (e.g. "read_mcq"), which several formatters share, so it cannot answer "was
    # number_line_read ever served?". Without this, formatter reachability can only be
    # measured by fingerprinting (format, visual_type) -- and a first attempt at that
    # mis-reported 62 unreachable pairs where the real number was 12.
    formatter_name: Optional[str] = None

    # ── Semantic leak detection (for audit) ────────────────────────────────────
    # For formatters that receive a QuestionContext with numeric operands:
    # - given_values: dict of all operands EXCEPT the blank_target (non-answer values)
    # - blank_target: the key in original ctx.values that is the unknown/answer
    # These allow the audit to distinguish between answers that appear in the stem
    # because they're legitimate givens vs. genuine leaks.
    given_values: Optional[Dict[str, Any]] = None
    blank_target: Optional[str] = None

    # ── Analytics capture ─────────────────────────────────────────────────────
    analytics: Dict[str, Any] = field(default_factory=lambda: {
        "time_to_answer_ms": None,
        "trap_triggered": None,
        "is_correct": None,
    })

    def to_dict(self) -> Dict[str, Any]:
        """Serialize to dict for API response."""
        import dataclasses
        return dataclasses.asdict(self)

# ═══════════════════════════════════════════════════════════════════════════════
# UTILITIES
# ═══════════════════════════════════════════════════════════════════════════════

def extract_discrete_level(profile: dict, key: str, options: list, default: str) -> str:
    """
    Extracts a discrete level from the difficulty profile.
    If the value is a string, it returns it directly (for frontend compatibility).
    If the value is a dict with 'level', it uses that.
    If the value is a float scalar, it maps it to the discrete option using 1/(d-1).
    """
    val = profile.get(key)
    if val is None:
        return default
    if isinstance(val, dict):
        val = val.get("level", val.get("scalar", default))
    if isinstance(val, str):
        return val
    try:
        scalar = float(val)
        d = len(options)
        if d <= 1:
            return options[0]
        idx = int(round(scalar * (d - 1)))
        idx = max(0, min(d - 1, idx))
        return options[idx]
    except (TypeError, ValueError):
        return default

def extract_continuous_scalar(profile: dict, key: str, default: float = 0.5) -> float:
    """
    Extracts a continuous scalar from the difficulty profile.
    Handles floats, dicts, and string fallbacks.
    """
    val = profile.get(key)
    if val is None:
        return default
    if isinstance(val, dict):
        val = val.get("scalar", val.get("level", default))
    try:
        return float(val)
    except (TypeError, ValueError):
        return default
