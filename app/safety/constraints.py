"""Pure effective-constraint computation and combined dish/preference checks."""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from app.safety.allergens import (
    ALLERGEN_DISCLAIMER,
    check_allergens,
    normalize_allergens,
)
from app.safety.diet import check_diet, stricter_diet


@dataclass(frozen=True)
class EffectiveConstraints:
    diet: str
    allergens: tuple[str, ...]
    untracked_allergens: tuple[str, ...]
    budget: int | None
    max_eta_min: int | None
    untracked_warning: str | None = None


@dataclass(frozen=True)
class DishSafetyResult:
    allowed: bool
    code: str | None = None
    reason: str | None = None
    untracked_warning: str | None = None
    disclaimer: str = ALLERGEN_DISCLAIMER


@dataclass(frozen=True)
class PreferenceCheckResult:
    ok: bool
    budget_exceeded: bool = False
    eta_exceeded: bool = False
    warnings: tuple[str, ...] = ()


def compute_effective_constraints(
    profile_diet: str,
    profile_allergens: Iterable[str],
    profile_budget: int | None = None,
    *,
    session_diet: str | None = None,
    session_allergens: Iterable[str] = (),
    session_budget: int | None = None,
    session_max_eta_min: int | None = None,
    request_diet: str | None = None,
    request_allergens: Iterable[str] = (),
    request_budget: int | None = None,
    request_max_eta_min: int | None = None,
) -> EffectiveConstraints:
    """Combine profile, session, and per-request constraints.

    - Diet: stricter only (profile <= session <= request in rank; never loosens).
    - Allergens: union only (profile | session | request; never loosens).
    - Budget & max ETA: preferences; latest explicit value wins
      (request > session > profile default for budget).
    """
    diet = stricter_diet(profile_diet, session_diet, request_diet)
    all_allergens = normalize_allergens(
        [*profile_allergens, *session_allergens, *request_allergens]
    )

    budget: int | None = profile_budget
    if session_budget is not None:
        budget = session_budget
    if request_budget is not None:
        budget = request_budget
    if budget is not None and budget < 0:
        raise ValueError(f"Budget must be non-negative, got {budget}")

    max_eta_min: int | None = None
    if session_max_eta_min is not None:
        max_eta_min = session_max_eta_min
    if request_max_eta_min is not None:
        max_eta_min = request_max_eta_min
    if max_eta_min is not None and max_eta_min <= 0:
        raise ValueError(f"max_eta_min must be positive, got {max_eta_min}")

    return EffectiveConstraints(
        diet=diet,
        allergens=all_allergens.canonical,
        untracked_allergens=all_allergens.untracked,
        budget=budget,
        max_eta_min=max_eta_min,
        untracked_warning=all_allergens.warning,
    )


def evaluate_dish_safety(
    *,
    dish_name: str,
    veg_type: str | None,
    jain_friendly: bool | None,
    allergens: Any,
    constraints: EffectiveConstraints,
) -> DishSafetyResult:
    """Run both fail-closed diet and allergen checks against effective constraints."""
    diet_res = check_diet(
        constraints.diet,
        veg_type=veg_type,
        jain_friendly=jain_friendly,
        allergens=allergens,
        dish_name=dish_name,
    )
    if not diet_res.allowed:
        return DishSafetyResult(
            allowed=False,
            code=diet_res.code,
            reason=diet_res.reason,
            untracked_warning=constraints.untracked_warning,
        )

    exclusions = [*constraints.allergens, *constraints.untracked_allergens]
    allergen_res = check_allergens(allergens, exclusions, dish_name=dish_name)
    if not allergen_res.allowed:
        return DishSafetyResult(
            allowed=False,
            code=allergen_res.code,
            reason=allergen_res.reason,
            untracked_warning=allergen_res.untracked_warning,
        )

    return DishSafetyResult(
        allowed=True,
        untracked_warning=allergen_res.untracked_warning,
    )


def check_order_preferences(
    *,
    total: int,
    eta_minutes: int,
    constraints: EffectiveConstraints,
) -> PreferenceCheckResult:
    """Check order preview total and ETA against user's latest preference limits."""
    warnings: list[str] = []
    budget_exceeded = False
    eta_exceeded = False

    if constraints.budget is not None and total > constraints.budget:
        budget_exceeded = True
        warnings.append(f"Order total ₹{total} exceeds your budget of ₹{constraints.budget}.")
    if constraints.max_eta_min is not None and eta_minutes > constraints.max_eta_min:
        eta_exceeded = True
        warnings.append(
            f"Estimated delivery {eta_minutes} min exceeds your limit of "
            f"{constraints.max_eta_min} min."
        )

    return PreferenceCheckResult(
        ok=not (budget_exceeded or eta_exceeded),
        budget_exceeded=budget_exceeded,
        eta_exceeded=eta_exceeded,
        warnings=tuple(warnings),
    )
