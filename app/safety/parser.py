"""Deterministic constraint parser for English and Hinglish user messages."""

import re
from dataclasses import dataclass

from app.safety.allergens import ALLERGEN_SYNONYMS, MULTI_ALLERGEN_SYNONYMS, normalize_allergens

_NUMBER_WORDS: dict[str, int] = {
    "zero": 0,
    "one": 1,
    "ek": 1,
    "two": 2,
    "three": 3,
    "teen": 3,
    "four": 4,
    "char": 4,
    "chaar": 4,
    "five": 5,
    "paanch": 5,
    "panch": 5,
    "six": 6,
    "chhe": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
}

# Known allergen vocabulary ordered longest-first so multi-word terms match before single tokens.
_ALLERGEN_TERMS = sorted(
    {*ALLERGEN_SYNONYMS.keys(), *MULTI_ALLERGEN_SYNONYMS.keys()},
    key=len,
    reverse=True,
)
_ALLERGEN_ALT = "|".join(re.escape(term) for term in _ALLERGEN_TERMS)

# Negations run BEFORE positive diet terms so "not vegetarian" / "non-veg" never sets veg.
_NONVEG_RE = re.compile(
    r"\b(non[\s\-]*veg(?:etarian)?|not\s+(?:a\s+)?veg(?:etarian)?|not\s+jain)\b",
    re.IGNORECASE,
)
_JAIN_RE = re.compile(r"\bjain\b", re.IGNORECASE)
_EGGETARIAN_RE = re.compile(r"\b(eggetarian|egg[\s\-]*etarian|andahari)\b", re.IGNORECASE)
_VEG_RE = re.compile(
    r"\b(pure\s+veg|vegetarian|veg|shakahari|sakahaari)\b",
    re.IGNORECASE,
)

# Allergen exclusion patterns (English + Hinglish).
_ALLERGEN_PREFIX_RE = re.compile(
    r"\b(?:no|without|avoid|exclude|skip|bina|bagair|"
    r"allergic\s+to|allergy\s+to|free\s+(?:of|from)|"
    r"can'?t\s+(?:eat|have)|cannot\s+(?:eat|have)|don'?t\s+(?:eat|have|want))\s+"
    r"([a-z][a-z_\-\s]{1,40})",
    re.IGNORECASE,
)
_ALLERGEN_FREE_RE = re.compile(
    r"\b([a-z][a-z_\-\s]{1,25})[\s\-]+free\b",
    re.IGNORECASE,
)
_ALLERGEN_SUFFIX_RE = re.compile(
    r"\b([a-z][a-z_\-\s]{1,25})\s+(?:nahi|nahin|mat|allerg(?:y|ic))\b",
    re.IGNORECASE,
)
_KNOWN_ALLERGEN_IN_SPAN_RE = re.compile(rf"\b({_ALLERGEN_ALT})\b", re.IGNORECASE)

# Common untracked food allergens recognized explicitly when stated as an allergy/exclusion.
_UNTRACKED_COMMON_ALLERGENS: frozenset[str] = frozenset(
    {
        "sesame",
        "til",
        "mustard",
        "sarson",
        "fish",
        "machli",
        "coconut",
        "nariyal",
        "celery",
        "lupin",
        "sulfite",
        "sulfites",
        "sulphite",
        "sulphites",
        "corn",
        "maize",
        "mushroom",
        "mushrooms",
        "msg",
        "garlic",
        "onion",
    }
)
_UNTRACKED_EXPLICIT_RE = re.compile(
    r"\b(?:allergic\s+to|allergy\s+to|intolerant\s+to|no|without|bina|avoid)\s+"
    r"([a-z][a-z_\-]{2,20})\b|\b([a-z][a-z_\-]{2,20})[\s\-]+(?:free|allergy)\b",
    re.IGNORECASE,
)

# Budget patterns (must NOT match time durations like "under 30 minutes").
_BUDGET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:under|below|within|max|maximum|upto|up\s+to|less\s+than|budget(?:\s+of)?|"
        r"make\s+it)\s*(?:₹|rs\.?|inr)?\s*(\d{2,6})\b(?!\s*(?:min|mins|minute|minutes|hr|hrs|hour|hours)\b)",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:₹|rs\.?|inr)\s*(\d{2,6})\s*(?:ke\s+andar|tak|se\s+kam|max|limit|budget)?\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(\d{2,6})\s*(?:rupees?|rs\.?|inr)?\s*(?:ke\s+andar|se\s+kam|tak)\b"
        r"(?!\s*(?:min|mins|minute|minutes)\b)",
        re.IGNORECASE,
    ),
)

# ETA patterns (English + Hinglish).
_ETA_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:in|within|under|below|less\s+than|max|arrives?\s+in|deliver(?:y|ed)?\s+in)\s*"
        r"(\d{1,3})\s*(?:min|mins|minute|minutes)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(\d{1,3})\s*(?:min|mins|minute|minutes)\s*(?:mein|me|ke\s+andar|tak|or\s+less)\b",
        re.IGNORECASE,
    ),
)

# Quantity patterns. Note: avoid bare "do" ("kar do" != 2) and avoid currency ("make it ₹500").
_QTY_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:make\s+it|set\s+(?:quantity|qty)\s+to|qty|quantity)\s+"
        r"(?!₹|rs\.?|inr)(\d{1,2}|zero|one|ek|two|three|teen|four|char|chaar|five|paanch|panch|six)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bfor\s+(one|two|three|four|five|six|\d{1,2})\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:order|add|get(?:\s+me)?|want|need)\s+(\d{1,2}|one|ek|two|three|four|five|six)\b"
        r"(?!\s*(?:₹|rs\.?|inr|min|mins|minute|minutes)\b)",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(\d{1,2}|one|ek|two|three|four|five|six)\s+"
        r"(?:plates?|bowls?|orders?|pieces?|pcs?|items?|servings?|biryanis?|dosas?|thalis?|rolls?)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\bremove\s+(?:it|that|this)\b", re.IGNORECASE),
)

_MILD_RE = re.compile(
    r"\b(less\s+spicy|not\s+spicy|non[\s\-]*spicy|mild|light|kam\s+tikha|kam\s+teekha)\b",
    re.IGNORECASE,
)
_SPICY_RE = re.compile(
    r"\b(extra\s+spicy|very\s+spicy|spicy|tikha|teekha|hot\s+and\s+spicy)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ParsedConstraints:
    diet: str | None = None
    allergens: tuple[str, ...] = ()
    untracked_allergens: tuple[str, ...] = ()
    budget: int | None = None
    max_eta_min: int | None = None
    quantity: int | None = None
    spice_intent: str | None = None
    untracked_warning: str | None = None


def _parse_diet(text: str) -> str | None:
    # Strip negated fragments first so "I'm not vegetarian, I want jain" or "non-veg" work safely.
    has_nonveg_negation = bool(_NONVEG_RE.search(text))
    cleaned = _NONVEG_RE.sub(" ", text)

    if _JAIN_RE.search(cleaned):
        return "jain"
    if _EGGETARIAN_RE.search(cleaned):
        return "eggetarian"
    if _VEG_RE.search(cleaned):
        return "veg"
    if has_nonveg_negation:
        return None
    return None


def _parse_allergens(text: str) -> tuple[tuple[str, ...], tuple[str, ...], str | None]:
    found_raw: list[str] = []

    for pattern in (_ALLERGEN_PREFIX_RE, _ALLERGEN_FREE_RE, _ALLERGEN_SUFFIX_RE):
        for match in pattern.finditer(text):
            span = match.group(1).replace("-", " ").replace("_", " ")
            for term_match in _KNOWN_ALLERGEN_IN_SPAN_RE.finditer(span):
                found_raw.append(term_match.group(1))

    for match in _UNTRACKED_EXPLICIT_RE.finditer(text):
        token = (match.group(1) or match.group(2) or "").strip().lower()
        if token in _UNTRACKED_COMMON_ALLERGENS:
            found_raw.append(token)

    norm = normalize_allergens(found_raw)
    return norm.canonical, norm.untracked, norm.warning


def _parse_budget(text: str) -> int | None:
    for pattern in _BUDGET_PATTERNS:
        match = pattern.search(text)
        if match:
            value = int(match.group(1))
            # Guard against matching "make it 2" (a quantity) as a budget.
            if value >= 50:
                return value
    return None


def _parse_eta(text: str) -> int | None:
    for pattern in _ETA_PATTERNS:
        match = pattern.search(text)
        if match:
            value = int(match.group(1))
            if value > 0:
                return value
    return None


def _parse_quantity(text: str) -> int | None:
    for pattern in _QTY_PATTERNS:
        match = pattern.search(text)
        if not match:
            continue
        if pattern.pattern.startswith(r"\bremove"):
            return 0
        raw = match.group(1).lower()
        val = int(raw) if raw.isdigit() else _NUMBER_WORDS.get(raw)
        if val is None:
            continue
        # Reject suspiciously large numbers if user meant price (e.g., "make it 50").
        if "make" in pattern.pattern and val >= 50:
            continue
        return val
    return None


def _parse_spice_intent(text: str) -> str | None:
    if _MILD_RE.search(text):
        return "mild"
    if _SPICY_RE.search(text):
        return "spicy"
    return None


def parse_constraints(message: str) -> ParsedConstraints:
    """Deterministically extract safety/preference constraints from a user message."""
    if not isinstance(message, str) or not message.strip():
        return ParsedConstraints()

    diet = _parse_diet(message)
    allergens, untracked, warning = _parse_allergens(message)
    budget = _parse_budget(message)
    max_eta_min = _parse_eta(message)
    quantity = _parse_quantity(message)
    spice_intent = _parse_spice_intent(message)

    return ParsedConstraints(
        diet=diet,
        allergens=allergens,
        untracked_allergens=untracked,
        budget=budget,
        max_eta_min=max_eta_min,
        quantity=quantity,
        spice_intent=spice_intent,
        untracked_warning=warning,
    )
