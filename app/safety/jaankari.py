"""Pure safety & intent helpers for GENIE SE JAANKARI (no DB, network, or I/O)."""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Literal

ESTIMATE_LABEL = (
    "Estimated nutrition values from INDB / USDA reference tables — not medical advice."
)

MEDICAL_ADVICE_NOTICE = (
    "I can't give medical or clinical nutrition advice. Since you mentioned a health condition, "
    "please consult a qualified doctor or registered dietitian before changing your diet. "
    "I can still help you filter menu items by diet and allergens."
)

GoalType = Literal["more_protein", "less_sugar", "more_sugar", "fewer_calories"]
MealSlot = Literal["breakfast", "lunch", "dinner", "snack"]
JaankariIntent = Literal["surprise", "try_another", "nutrition_goal", "nutrition_log", "view_log"]

_HEALTH_CONDITION_RE = re.compile(
    r"\b("
    r"diabetes|diabetic|sugar\s+patient|insulin|blood\s+sugar|prediabetic|prediabetes|"
    r"pregnan(?:t|cy)|gestational|breastfeeding|lactating|"
    r"eating\s+disorder|anorex(?:ia|ic)|bulim(?:ia|ic)|binge\s+eating|purge|"
    r"kidney\s+disease|renal|dialysis|heart\s+disease|cardiac|hypertension|"
    r"high\s+bp|blood\s+pressure|pcos|pcod|thyroid|hypothyroid|cholesterol|"
    r"celiac|crohn|ulcer|liver\s+disease|fatty\s+liver|cancer"
    r")\b",
    re.IGNORECASE,
)

_SURPRISE_RE = re.compile(
    r"("
    r"i\s+don'?t\s+know\s+what\s+to\s+order|"
    r"don'?t\s+know\s+what\s+to\s+eat|"
    r"surprise\s+me|"
    r"pick\s+(?:something|one)\s+for\s+me|"
    r"choose\s+for\s+me|"
    r"decide\s+for\s+me|"
    r"kuch\s+bhi\s+(?:mangwa|order|bata)|"
    r"aaj\s+kya\s+kha(?:u|un|oon|ye|yen)|"
    r"kya\s+order\s+kar(?:u|un|oon)|"
    r"samajh\s+nahi\s+aa\s+raha"
    r")",
    re.IGNORECASE,
)

_TRY_ANOTHER_RE = re.compile(
    r"^\s*("
    r"try\s+another|another\s+one|something\s+else|next\s+one|"
    r"koi\s+aur|dusra\s+(?:dikhao|batao|do)|aur\s+kuch"
    r")[!.?\s]*$",
    re.IGNORECASE,
)

_VIEW_LOG_RE = re.compile(
    r"("
    r"today'?s?\s+(?:nutrition|total|log|calories|macros)|"
    r"my\s+meal\s+log|"
    r"what\s+did\s+i\s+eat\s+today|"
    r"aaj\s+maine\s+kya\s+khaya|"
    r"running\s+total"
    r")",
    re.IGNORECASE,
)

_LOG_LEAD_RE = re.compile(
    r"("
    r"\bi\s+(?:just\s+)?(?:had|ate|eaten|drank|consumed|logged?)\b|"
    r"\bmaine\s+.*?\b(?:khaya|khayi|khaye|piya|piyi)\b|"
    r"\bfor\s+(?:breakfast|lunch|dinner|snack|brunch)\b|"
    r"\blog\s+(?:my|a|\d+)\b|"
    r"\badd\s+to\s+(?:my\s+)?(?:food|meal)\s+log\b"
    r")",
    re.IGNORECASE,
)

_WORD_NUMBERS: dict[str, float] = {
    "a": 1.0,
    "an": 1.0,
    "one": 1.0,
    "ek": 1.0,
    "two": 2.0,
    "do": 2.0,
    "three": 3.0,
    "teen": 3.0,
    "four": 4.0,
    "char": 4.0,
    "chaar": 4.0,
    "five": 5.0,
    "paanch": 5.0,
    "panch": 5.0,
    "half": 0.5,
    "aadha": 0.5,
    "aadhi": 0.5,
}

_SLOT_RE: list[tuple[MealSlot, re.Pattern[str]]] = [
    ("breakfast", re.compile(r"\b(breakfast|nashta|nashte|morning|subah)\b", re.IGNORECASE)),
    ("lunch", re.compile(r"\b(lunch|dopahar|afternoon)\b", re.IGNORECASE)),
    ("dinner", re.compile(r"\b(dinner|raat|night|supper)\b", re.IGNORECASE)),
    ("snack", re.compile(r"\b(snack|snacks|evening|shaam|sham|tea\s*time)\b", re.IGNORECASE)),
]

_ACCOMPANIMENT_HINTS: dict[str, str] = {
    "idli": "Any sambar or chutney with it?",
    "dosa": "Any sambar or chutney with it?",
    "paratha": "Any curd, butter, or pickle with it?",
    "roti": "Any dal, sabzi, or ghee with it?",
    "plain_rice": "Any dal or curry with it?",
}

_LEADING_PHRASES_RE = re.compile(
    r"^\s*(?:i\s+(?:just\s+)?(?:had|ate|drank|consumed|log(?:ged)?)|maine|log)\s+",
    re.IGNORECASE,
)
_TRAILING_SLOT_RE = re.compile(
    r"\s+(?:for\s+(?:breakfast|lunch|dinner|snack|brunch)|"
    r"in\s+the\s+(?:morning|evening|afternoon|night)|"
    r"(?:khaya|khayi|khaye|piya|piyi|today|nashte?\s+mein|lunch\s+mein|dinner\s+mein))\s*[.!?]*$",
    re.IGNORECASE,
)
_VARIANT_SUFFIX_RE = re.compile(
    r"\s*\((?:combo|large|regular|special|mini|half|full)\)\s*$",
    re.IGNORECASE,
)
_LEADING_QTY_RE = re.compile(
    r"^(?P<qty>\d+(?:\.\d+)?|a|an|one|two|three|four|five|half|ek|do|teen|char|chaar|paanch|panch|aadha|aadhi)\s+"
    r"(?:(?P<unit>plate|plates|bowl|bowls|katori|katoris|cup|cups|glass|glasses|piece|pieces|pc|pcs|slice|slices|bar|bars|serving|servings|gm|g|grams?)\s+(?:of\s+)?)?"
    r"(?P<food>.+)$",
    re.IGNORECASE,
)

MACRO_KEYS: tuple[str, ...] = (
    "calories_kcal",
    "protein_g",
    "carbs_g",
    "sugar_g",
    "fat_g",
)


@dataclass(frozen=True)
class ParsedMealEntry:
    raw_text: str
    food_query: str
    quantity: float | None
    unit: str | None
    meal_slot: MealSlot
    needs_quantity: bool
    followup_question: str | None = None


def detect_health_condition(text: str) -> str | None:
    """Return matched health-condition keyword if medical deflection is required."""
    m = _HEALTH_CONDITION_RE.search(text or "")
    return m.group(1).lower() if m else None


def detect_nutrition_goal(text: str) -> GoalType | None:
    """Parse explicit nutrition goals in English or Hinglish."""
    t = (text or "").lower()
    if re.search(
        r"\b(more\s+protein|high\s+protein|zyada\s+protein|protein\s+rich|extra\s+protein)\b", t
    ):
        return "more_protein"
    if re.search(
        r"\b(less\s+sugar|low\s+sugar|kam\s+sugar|kam\s+meetha|sugar\s+kam|no\s+sugar|sugar[-\s]*free)\b",
        t,
    ):
        return "less_sugar"
    if re.search(
        r"\b(more\s+sugar|high\s+sugar|zyada\s+meetha|something\s+sweet|sweet\s+craving|meetha)\b",
        t,
    ):
        return "more_sugar"
    if re.search(
        r"\b(fewer\s+calories|less\s+calories|low\s+calorie|low\s+cal|kam\s+calorie|light\s+meal|lighter\s+option)\b",
        t,
    ):
        return "fewer_calories"
    return None


def detect_jaankari_intent(text: str) -> JaankariIntent | None:
    """Classify a chat turn into a Genie Se Jaankari flow when clearly matched."""
    t = (text or "").strip()
    if not t:
        return None
    if _TRY_ANOTHER_RE.search(t):
        return "try_another"
    if _SURPRISE_RE.search(t):
        return "surprise"
    if _VIEW_LOG_RE.search(t):
        return "view_log"
    if detect_nutrition_goal(t) is not None and not _LOG_LEAD_RE.search(t):
        return "nutrition_goal"
    if _LOG_LEAD_RE.search(t):
        return "nutrition_log"
    return None


def _detect_meal_slot(text: str) -> MealSlot:
    for slot, pattern in _SLOT_RE:
        if pattern.search(text):
            return slot
    return "snack"


def parse_meal_entry(text: str, *, explicit_quantity: float | None = None) -> ParsedMealEntry:
    """Extract food name, optional quantity, unit, and meal slot from casual English/Hinglish."""
    raw = (text or "").strip()
    slot = _detect_meal_slot(raw)
    cleaned = _LEADING_PHRASES_RE.sub("", raw)
    cleaned = _TRAILING_SLOT_RE.sub("", cleaned).strip(" .,!?")
    cleaned = re.sub(
        r"\s+for\s+(breakfast|lunch|dinner|snack|brunch)\b.*$", "", cleaned, flags=re.IGNORECASE
    ).strip()

    qty: float | None = explicit_quantity
    unit: str | None = None
    food_query = cleaned

    m = _LEADING_QTY_RE.match(cleaned)
    if m:
        qty_token = m.group("qty").lower()
        parsed_qty = _WORD_NUMBERS.get(qty_token)
        if parsed_qty is None:
            try:
                parsed_qty = float(qty_token)
            except ValueError:
                parsed_qty = None
        if qty is None:
            qty = parsed_qty
        unit = m.group("unit").lower() if m.group("unit") else None
        food_query = m.group("food").strip(" .,!?")

    needs_qty = qty is None
    followup: str | None = None
    if needs_qty:
        base_hint = next(
            (hint for key, hint in _ACCOMPANIMENT_HINTS.items() if key in food_query.lower()),
            "",
        )
        label = food_query or "that"
        followup = f"How many / what serving size of {label} did you have?"
        if base_hint:
            followup = f"{followup} {base_hint}"

    return ParsedMealEntry(
        raw_text=raw,
        food_query=food_query,
        quantity=qty,
        unit=unit,
        meal_slot=slot,
        needs_quantity=needs_qty,
        followup_question=followup,
    )


def normalize_food_slug(name: str) -> str:
    """Normalize a menu dish name (stripping trailing size/combo variants) to lookup slug."""
    s = (name or "").strip().lower()
    if s == "veg thali (coastal)":
        return "veg_thali_coastal"
    s = _VARIANT_SUFFIX_RE.sub("", s).strip()
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return s


def scale_nutrition(
    item: dict[str, Any] | None,
    quantity: float,
) -> dict[str, float | None]:
    """Scale nullable reference nutrition by quantity; missing values stay None."""
    if item is None:
        return {k: None for k in MACRO_KEYS}
    out: dict[str, float | None] = {}
    for k in MACRO_KEYS:
        val = item.get(k)
        out[k] = round(float(val) * float(quantity), 1) if val is not None else None
    return out


def compute_macro_totals(entries: Iterable[dict[str, Any]]) -> dict[str, float | None]:
    """Sum nullable macros across logged meals; returns None if no entry has that value."""
    sums: dict[str, float] = {}
    counts: dict[str, int] = dict.fromkeys(MACRO_KEYS, 0)
    for entry in entries:
        for k in MACRO_KEYS:
            val = entry.get(k)
            if val is not None:
                sums[k] = sums.get(k, 0.0) + float(val)
                counts[k] += 1
    return {k: (round(sums[k], 1) if counts[k] > 0 else None) for k in MACRO_KEYS}


def format_macro_value(value: float | None, suffix: str) -> str:
    """Render a macro for user display, labeling missing values as 'unavailable'."""
    if value is None:
        return "unavailable"
    rounded = int(value) if float(value).is_integer() else round(float(value), 1)
    return f"{rounded}{suffix}"
