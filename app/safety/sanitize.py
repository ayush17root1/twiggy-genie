"""Pure text sanitization and model-facing field allowlists against prompt injection."""

import html
import re
from collections.abc import Mapping
from typing import Any

MAX_NAME_LENGTH = 120
MAX_TEXT_LENGTH = 300

# Remove ASCII control chars (except normal space) plus zero-width and bidi override chars.
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2066-\u2069]")
_SCRIPT_STYLE_RE = re.compile(
    r"<\s*(script|style)\b[^>]*>.*?<\s*/\s*\1\s*>",
    re.IGNORECASE | re.DOTALL,
)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_WHITESPACE_RE = re.compile(r"\s+")

# Explicit allowlists ensure restaurant.description (and any untrusted extra keys) never leak.
SAFE_RESTAURANT_KEYS: frozenset[str] = frozenset(
    {
        "id",
        "restaurant_id",
        "name",
        "city",
        "cuisine",
        "lat",
        "lng",
        "rating",
        "open_hours",
        "is_open",
        "open_now",
        "price_band",
        "eta_minutes",
        "distance_km",
    }
)
SAFE_DISH_KEYS: frozenset[str] = frozenset(
    {
        "id",
        "dish_id",
        "restaurant_id",
        "name",
        "veg_type",
        "jain_friendly",
        "spice_level",
        "allergens",
        "price",
        "prep_minutes",
        "rating",
    }
)


def strip_control_chars(text: str) -> str:
    """Replace control, zero-width, and bidi override characters with spaces."""
    return _CONTROL_CHARS_RE.sub(" ", text)


def strip_markup(text: str) -> str:
    """Remove HTML/XML tags and script/style blocks from untrusted text."""
    unescaped = html.unescape(text)
    without_scripts = _SCRIPT_STYLE_RE.sub(" ", unescaped)
    without_tags = _HTML_TAG_RE.sub(" ", without_scripts)
    # Remove any stray unclosed angle brackets used to fake XML/system tags.
    return without_tags.replace("<", " ").replace(">", " ")


def sanitize_text(value: Any, *, max_length: int = MAX_NAME_LENGTH) -> str:
    """Sanitize untrusted free text: strip control chars & markup, collapse spaces, cap length."""
    if value is None:
        return ""
    raw = str(value)
    cleaned = strip_markup(strip_control_chars(raw))
    collapsed = _WHITESPACE_RE.sub(" ", cleaned).strip()
    if max_length > 0 and len(collapsed) > max_length:
        return collapsed[:max_length].rstrip()
    return collapsed


def sanitize_dish_for_model(dish: Mapping[str, Any]) -> dict[str, Any]:
    """Return an allowlisted, sanitized dish dict safe to expose over MCP or to a model."""
    out: dict[str, Any] = {}
    for key in SAFE_DISH_KEYS:
        if key not in dish:
            continue
        val = dish[key]
        if key == "name":
            out[key] = sanitize_text(val, max_length=MAX_NAME_LENGTH)
        elif key == "allergens":
            if val is None or not isinstance(val, (list, tuple, set)):
                out[key] = None
            else:
                out[key] = [sanitize_text(item, max_length=40) for item in val]
        else:
            out[key] = val
    return out


def sanitize_restaurant_for_model(
    restaurant: Mapping[str, Any],
    *,
    safe_dishes: list[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Return an allowlisted, sanitized restaurant dict with `description` always excluded."""
    out: dict[str, Any] = {}
    for key in SAFE_RESTAURANT_KEYS:
        if key not in restaurant:
            continue
        val = restaurant[key]
        if key in ("name", "city", "cuisine", "open_hours"):
            out[key] = sanitize_text(val, max_length=MAX_NAME_LENGTH)
        else:
            out[key] = val
    if safe_dishes is not None:
        out["dishes"] = [sanitize_dish_for_model(d) for d in safe_dishes]
    return out
