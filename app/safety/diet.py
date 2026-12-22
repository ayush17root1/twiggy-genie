"""Pure diet eligibility and fail-closed contradiction checks."""

import re
from collections.abc import Iterable
from dataclasses import dataclass

from app.config import VALID_DIETS
from app.safety.allergens import normalize_allergens

# Higher rank = stricter diet. Session rules may only move upward in rank.
DIET_RANK: dict[str, int] = {
    "nonveg": 0,
    "eggetarian": 1,
    "veg": 2,
    "jain": 3,
}

VALID_VEG_TYPES: frozenset[str] = frozenset({"veg", "egg", "nonveg"})

_MEAT_OR_FISH_RE = re.compile(
    r"\b(chicken|mutton|lamb|beef|pork|fish|prawn|prawns|shrimp|crab|"
    r"lobster|squid|calamari|meat|keema|bacon|ham|pepperoni)\b",
    re.IGNORECASE,
)
_EGG_NAME_RE = re.compile(r"\b(egg|eggs|anda|ande|omelette|omlette)\b", re.IGNORECASE)


@dataclass(frozen=True)
class DietCheckResult:
    allowed: bool
    code: str | None = None
    reason: str | None = None


def normalize_diet(diet: str | None) -> str:
    """Normalize a diet string to one of VALID_DIETS, raising ValueError if invalid."""
    if not isinstance(diet, str):
        raise ValueError(f"Invalid diet {diet!r}; expected one of {VALID_DIETS}")
    cleaned = diet.strip().lower().replace("-", "").replace(" ", "")
    aliases = {
        "vegetarian": "veg",
        "pureveg": "veg",
        "shakahari": "veg",
        "nonvegetarian": "nonveg",
        "egg": "eggetarian",
        "ovovegetarian": "eggetarian",
    }
    canonical = aliases.get(cleaned, cleaned)
    if canonical not in DIET_RANK:
        raise ValueError(f"Invalid diet {diet!r}; expected one of {VALID_DIETS}")
    return canonical


def stricter_diet(*diets: str | None) -> str:
    """Return the strictest diet among provided values (defaults to 'nonveg' if all None)."""
    normalized = [normalize_diet(d) for d in diets if d is not None]
    if not normalized:
        return "nonveg"
    return max(normalized, key=lambda d: DIET_RANK[d])


def check_diet(
    effective_diet: str,
    *,
    veg_type: str | None,
    jain_friendly: bool | None,
    allergens: Iterable[str] | None = None,
    dish_name: str = "",
) -> DietCheckResult:
    """Fail-closed diet eligibility check.

    Rules:
    - jain: veg_type == 'veg', jain_friendly is True, no egg, no meat/fish.
    - veg: veg_type == 'veg', no egg, no meat/fish.
    - eggetarian: veg_type in ('veg', 'egg'), no meat/fish.
    - nonveg: any valid veg_type.
    Missing or contradictory metadata blocks the dish rather than guessing.
    """
    label = dish_name or "Dish"
    try:
        diet = normalize_diet(effective_diet)
    except ValueError:
        return DietCheckResult(
            allowed=False,
            code="DIET_DATA_INVALID",
            reason=f"{label} is blocked because user diet {effective_diet!r} is invalid.",
        )

    if not isinstance(veg_type, str) or veg_type not in VALID_VEG_TYPES:
        return DietCheckResult(
            allowed=False,
            code="DIET_DATA_MISSING",
            reason=f"{label} is blocked because its diet label is missing or invalid.",
        )

    if diet == "nonveg":
        return DietCheckResult(allowed=True)

    has_meat_or_fish_name = bool(dish_name and _MEAT_OR_FISH_RE.search(dish_name))
    has_egg_name = bool(dish_name and _EGG_NAME_RE.search(dish_name))
    has_egg_allergen = False
    if isinstance(allergens, (list, tuple, set)):
        has_egg_allergen = "egg" in normalize_allergens(allergens).canonical

    # Eggetarian allows veg or egg dishes, never meat/fish (even if mislabelled).
    if diet == "eggetarian":
        if veg_type == "nonveg":
            return DietCheckResult(
                allowed=False,
                code="DIET_BLOCKED",
                reason=f"{label} is non-veg and blocked for eggetarian diet.",
            )
        if has_meat_or_fish_name:
            return DietCheckResult(
                allowed=False,
                code="DIET_DATA_CONTRADICTION",
                reason=f"{label} name indicates meat/fish despite veg_type={veg_type!r}.",
            )
        return DietCheckResult(allowed=True)

    # veg and jain forbid nonveg, egg, and contradictory labels/names.
    if veg_type != "veg":
        return DietCheckResult(
            allowed=False,
            code="DIET_BLOCKED",
            reason=f"{label} is {veg_type} and blocked for {diet} diet.",
        )
    if has_meat_or_fish_name or has_egg_name or has_egg_allergen:
        return DietCheckResult(
            allowed=False,
            code="DIET_DATA_CONTRADICTION",
            reason=f"{label} conflicts with {diet} diet (egg or meat/fish indicator found).",
        )

    if diet == "jain":
        if jain_friendly is not True:
            return DietCheckResult(
                allowed=False,
                code="DIET_BLOCKED",
                reason=f"{label} is not marked Jain-friendly.",
            )
        return DietCheckResult(allowed=True)

    return DietCheckResult(allowed=True)
