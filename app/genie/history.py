"""Safe conversation history trimming and compact tool-result serialization."""

import json
from typing import Any


def trim_history(messages: list[dict[str, Any]], *, max_messages: int = 24) -> list[dict[str, Any]]:
    """Trim chat history without ever separating an assistant tool_calls message from its results.

    Always preserves leading `system` messages and aligns the cut point to a non-tool message.
    """
    if len(messages) <= max_messages:
        return list(messages)

    system_prefix: list[dict[str, Any]] = []
    rest: list[dict[str, Any]] = []
    for msg in messages:
        if not rest and msg.get("role") == "system":
            system_prefix.append(msg)
        else:
            rest.append(msg)

    budget = max(2, max_messages - len(system_prefix))
    if len(rest) <= budget:
        return list(messages)

    start = len(rest) - budget
    # Advance past orphaned tool-result messages so every tool result keeps its parent call.
    while start < len(rest) and rest[start].get("role") == "tool":
        start += 1
    # Also step forward if the message immediately before was an assistant tool_calls with results
    # skipped (already handled above because those results have role='tool').
    return system_prefix + rest[start:]


def compact_tool_result(tool_name: str, payload: dict[str, Any]) -> str:
    """Serialize tool output compactly for LLM context windows while keeping safety fields."""
    if tool_name == "search_restaurants":
        compact = {
            "total_found": payload.get("total_found", 0),
            "effective_diet": payload.get("effective_diet"),
            "excluded_allergens": payload.get("excluded_allergens", []),
            "untracked_warning": payload.get("untracked_warning"),
            "restaurants": [
                {
                    "id": r.get("id"),
                    "name": r.get("name"),
                    "cuisine": r.get("cuisine"),
                    "rating": r.get("rating"),
                    "is_open": r.get("is_open"),
                    "eta_minutes": r.get("eta_minutes"),
                    "dishes": [
                        {
                            "dish_id": d.get("dish_id"),
                            "name": d.get("name"),
                            "price": d.get("price"),
                            "veg_type": d.get("veg_type"),
                            "jain": d.get("jain_friendly"),
                            "spice": d.get("spice_level"),
                            "prep_min": d.get("prep_minutes"),
                            "allergens": d.get("allergens"),
                            "eta": d.get("eta_minutes"),
                        }
                        for d in r.get("dishes", [])
                    ],
                }
                for r in payload.get("restaurants", [])
            ],
        }
        return json.dumps(compact, separators=(",", ":"))

    if tool_name == "get_menu":
        rest = payload.get("restaurant", {})
        compact = {
            "restaurant": {
                "id": rest.get("id"),
                "name": rest.get("name"),
                "cuisine": rest.get("cuisine"),
                "is_open": rest.get("is_open"),
                "rating": rest.get("rating"),
            },
            "hidden_count": payload.get("hidden_count", 0),
            "effective_diet": payload.get("effective_diet"),
            "excluded_allergens": payload.get("excluded_allergens", []),
            "untracked_warning": payload.get("untracked_warning"),
            "dishes": [
                {
                    "dish_id": d.get("dish_id"),
                    "name": d.get("name"),
                    "price": d.get("price"),
                    "veg_type": d.get("veg_type"),
                    "jain": d.get("jain_friendly"),
                    "spice": d.get("spice_level"),
                    "prep_min": d.get("prep_minutes"),
                    "allergens": d.get("allergens"),
                    "eta": d.get("eta_minutes"),
                }
                for d in payload.get("dishes", [])[:15]
            ],
        }
        return json.dumps(compact, separators=(",", ":"))

    return json.dumps(payload, separators=(",", ":"))
