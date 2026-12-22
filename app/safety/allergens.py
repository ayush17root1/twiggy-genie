"""Pure allergen normalization and fail-closed checking rules."""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from app.config import TRACKED_ALLERGENS

TRACKED_ALLERGENS_SET: frozenset[str] = frozenset(TRACKED_ALLERGENS)

ALLERGEN_DISCLAIMER = (
    "Allergen filtering uses dataset labels and is not a medical guarantee. "
    "Always confirm with the restaurant for severe allergies."
)

# Single canonical mappings (English + common Indian/Hinglish terms + plurals).
ALLERGEN_SYNONYMS: dict[str, str] = {
    # peanut
    "peanut": "peanut",
    "peanuts": "peanut",
    "groundnut": "peanut",
    "groundnuts": "peanut",
    "ground nut": "peanut",
    "ground nuts": "peanut",
    "moongphali": "peanut",
    "mungphali": "peanut",
    "moongfali": "peanut",
    "mungfali": "peanut",
    "singdana": "peanut",
    "shengdana": "peanut",
    "peanut butter": "peanut",
    # dairy
    "dairy": "dairy",
    "milk": "dairy",
    "lactose": "dairy",
    "doodh": "dairy",
    "dudh": "dairy",
    "paneer": "dairy",
    "cheese": "dairy",
    "butter": "dairy",
    "ghee": "dairy",
    "cream": "dairy",
    "malai": "dairy",
    "curd": "dairy",
    "dahi": "dairy",
    "yogurt": "dairy",
    "yoghurt": "dairy",
    "buttermilk": "dairy",
    "whey": "dairy",
    "casein": "dairy",
    # gluten
    "gluten": "gluten",
    "wheat": "gluten",
    "gehu": "gluten",
    "gehun": "gluten",
    "maida": "gluten",
    "atta": "gluten",
    "barley": "gluten",
    "rye": "gluten",
    "semolina": "gluten",
    "rava": "gluten",
    "sooji": "gluten",
    "suji": "gluten",
    "seitan": "gluten",
    # tree_nut
    "tree_nut": "tree_nut",
    "tree_nuts": "tree_nut",
    "tree nut": "tree_nut",
    "tree nuts": "tree_nut",
    "treenut": "tree_nut",
    "treenuts": "tree_nut",
    "almond": "tree_nut",
    "almonds": "tree_nut",
    "badam": "tree_nut",
    "cashew": "tree_nut",
    "cashews": "tree_nut",
    "kaju": "tree_nut",
    "walnut": "tree_nut",
    "walnuts": "tree_nut",
    "akhrot": "tree_nut",
    "pistachio": "tree_nut",
    "pistachios": "tree_nut",
    "pista": "tree_nut",
    "hazelnut": "tree_nut",
    "hazelnuts": "tree_nut",
    "pecan": "tree_nut",
    "pecans": "tree_nut",
    "macadamia": "tree_nut",
    "pine nut": "tree_nut",
    "pine nuts": "tree_nut",
    "brazil nut": "tree_nut",
    "brazil nuts": "tree_nut",
    # soy
    "soy": "soy",
    "soya": "soy",
    "soybean": "soy",
    "soybeans": "soy",
    "soyabean": "soy",
    "soyabeans": "soy",
    "soy sauce": "soy",
    "soya sauce": "soy",
    "tofu": "soy",
    "edamame": "soy",
    "miso": "soy",
    "tempeh": "soy",
    "tamari": "soy",
    # egg
    "egg": "egg",
    "eggs": "egg",
    "anda": "egg",
    "ande": "egg",
    "egg white": "egg",
    "egg yolk": "egg",
    # shellfish
    "shellfish": "shellfish",
    "shell fish": "shellfish",
    "prawn": "shellfish",
    "prawns": "shellfish",
    "shrimp": "shellfish",
    "shrimps": "shellfish",
    "jhinga": "shellfish",
    "crab": "shellfish",
    "crabs": "shellfish",
    "kekda": "shellfish",
    "lobster": "shellfish",
    "lobsters": "shellfish",
    "squid": "shellfish",
    "calamari": "shellfish",
    "clam": "shellfish",
    "clams": "shellfish",
    "mussel": "shellfish",
    "mussels": "shellfish",
    "oyster": "shellfish",
    "oysters": "shellfish",
    "scallop": "shellfish",
    "scallops": "shellfish",
}

# Broad terms expand conservatively so neither nut class is ever missed.
MULTI_ALLERGEN_SYNONYMS: dict[str, tuple[str, ...]] = {
    "nut": ("peanut", "tree_nut"),
    "nuts": ("peanut", "tree_nut"),
}


@dataclass(frozen=True)
class AllergenNormalizationResult:
    canonical: tuple[str, ...]
    untracked: tuple[str, ...]
    warning: str | None = None


@dataclass(frozen=True)
class AllergenCheckResult:
    allowed: bool
    code: str | None = None
    reason: str | None = None
    matched: tuple[str, ...] = ()
    untracked_warning: str | None = None
    disclaimer: str = ALLERGEN_DISCLAIMER


def _clean_token(token: str) -> str:
    return " ".join(token.strip().lower().replace("-", " ").split())


def format_untracked_allergen_warning(untracked: Iterable[str]) -> str | None:
    """Return a clear plain-language warning when untracked allergens are requested."""
    items = sorted({t for t in untracked if t})
    if not items:
        return None
    listed = ", ".join(items)
    tracked = ", ".join(TRACKED_ALLERGENS)
    return (
        f"Note: the dataset does not track allergen '{listed}' (tracked: {tracked}). "
        "I cannot confirm that dishes are safe for untracked allergens. "
        f"{ALLERGEN_DISCLAIMER}"
    )


def normalize_single_allergen(raw: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Normalize one allergen string into (tracked_canonical, untracked_tokens)."""
    key = _clean_token(raw)
    if not key:
        return (), ()
    if key in MULTI_ALLERGEN_SYNONYMS:
        return MULTI_ALLERGEN_SYNONYMS[key], ()
    underscore_key = key.replace(" ", "_")
    if key in ALLERGEN_SYNONYMS:
        return (ALLERGEN_SYNONYMS[key],), ()
    if underscore_key in ALLERGEN_SYNONYMS:
        return (ALLERGEN_SYNONYMS[underscore_key],), ()
    if underscore_key in TRACKED_ALLERGENS_SET:
        return (underscore_key,), ()
    return (), (underscore_key,)


def normalize_allergens(raw_items: Iterable[str]) -> AllergenNormalizationResult:
    """Normalize a collection of allergen strings, separating tracked vs untracked."""
    tracked: set[str] = set()
    untracked: set[str] = set()
    for item in raw_items:
        if not isinstance(item, str):
            continue
        found_tracked, found_untracked = normalize_single_allergen(item)
        tracked.update(found_tracked)
        untracked.update(found_untracked)
    sorted_tracked = tuple(sorted(tracked))
    sorted_untracked = tuple(sorted(untracked))
    return AllergenNormalizationResult(
        canonical=sorted_tracked,
        untracked=sorted_untracked,
        warning=format_untracked_allergen_warning(sorted_untracked),
    )


def check_allergens(
    dish_allergens: Any,
    required_exclusions: Iterable[str],
    *,
    dish_name: str = "",
) -> AllergenCheckResult:
    """Check whether a dish passes allergen exclusions.

    Rules:
    - Missing/null/non-list allergen data fails closed (ALLERGEN_DATA_MISSING).
    - Explicit empty list [] is valid and means no allergens listed in the dataset.
    - Any overlap with normalized required exclusions fails (ALLERGEN_BLOCKED).
    - Untracked exclusions never claim safety; a warning is always returned.
    """
    label = dish_name or "Dish"
    exclusions = normalize_allergens(required_exclusions)

    if dish_allergens is None or not isinstance(dish_allergens, (list, tuple, set)):
        return AllergenCheckResult(
            allowed=False,
            code="ALLERGEN_DATA_MISSING",
            reason=f"{label} is blocked because allergen data is missing.",
            untracked_warning=exclusions.warning,
        )

    if any(not isinstance(item, str) for item in dish_allergens):
        return AllergenCheckResult(
            allowed=False,
            code="ALLERGEN_DATA_MISSING",
            reason=f"{label} is blocked because allergen data is malformed.",
            untracked_warning=exclusions.warning,
        )

    # Normalize dish tokens too; if a dataset token is unknown we still compare it directly.
    dish_norm = normalize_allergens(dish_allergens)
    dish_tracked = set(dish_norm.canonical)
    dish_raw = set(dish_norm.untracked)

    matched = sorted(
        dish_tracked.intersection(exclusions.canonical)
        | dish_raw.intersection(exclusions.untracked)
    )
    if matched:
        joined = ", ".join(matched)
        return AllergenCheckResult(
            allowed=False,
            code="ALLERGEN_BLOCKED",
            reason=f"{label} contains {joined}.",
            matched=tuple(matched),
            untracked_warning=exclusions.warning,
        )

    return AllergenCheckResult(
        allowed=True,
        untracked_warning=exclusions.warning,
    )
