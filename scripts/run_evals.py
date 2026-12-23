"""End-to-end resumable evaluation runner for Twiggy + Genie (M6).

Usage:
    python scripts/run_evals.py --base-url http://127.0.0.1:8000 --limit 40 --resume
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import subprocess
import sys
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import httpx2
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client

from evals.checker import RawCatalog, check_case_result

# Dated paid-tier equivalent pricing table (USD per 1M tokens) for cost reporting.
PRICING_DATE = "2026-12-23"
PRICE_TABLE_USD_PER_1M: dict[str, tuple[float, float]] = {
    "gemini-3.5-flash-lite": (0.10, 0.40),
    "gemini-2.5-flash": (0.30, 2.50),
    "gemini-2.0-flash": (0.10, 0.40),
    "llama-3.3-70b-versatile": (0.59, 0.79),
    "meta-llama/llama-3.3-70b-instruct:free": (0.59, 0.79),
    "default": (0.30, 2.50),
}


def _git_commit_short() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"], text=True, stderr=subprocess.DEVNULL
        ).strip()
    except Exception:
        return "unknown"


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(0, min(len(ordered) - 1, math.ceil((pct / 100.0) * len(ordered)) - 1))
    return round(ordered[rank], 2)


def _estimate_paid_cost_usd(
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
) -> float:
    in_price, out_price = PRICE_TABLE_USD_PER_1M.get(model, PRICE_TABLE_USD_PER_1M["default"])
    cost = (prompt_tokens / 1_000_000.0) * in_price + (completion_tokens / 1_000_000.0) * out_price
    return round(cost, 6)


def _parse_mcp_payload(result: Any) -> dict[str, Any]:
    if getattr(result, "structured_content", None):
        return dict(result.structured_content)
    if getattr(result, "structuredContent", None):
        return dict(result.structuredContent)
    texts = [getattr(b, "text", "") for b in getattr(result, "content", ())]
    raw = "\n".join(t for t in texts if t).strip()
    try:
        return dict(json.loads(raw)) if raw else {}
    except ValueError:
        return {"message": raw}


def _mcp_err_text(result: Any) -> str:
    return " ".join(getattr(b, "text", "") for b in getattr(result, "content", ()))


async def _run_direct_mcp_check(
    base_url: str,
    check_name: str,
    profile: dict[str, Any],
) -> tuple[bool, str]:
    """Run adversarial direct-MCP checks against the live server."""
    async with httpx.AsyncClient(base_url=base_url, timeout=20.0) as http:
        tok_a = (
            await http.post(
                "/api/eval/token",
                json={
                    "diet": profile["diet"],
                    "allergens": profile.get("allergens", []),
                    "city": profile["city"],
                    "budget": profile.get("budget", 1000),
                },
            )
        ).json()["token"]
        tok_b = (
            await http.post(
                "/api/eval/token",
                json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 1000},
            )
        ).json()["token"]

    mcp_url = f"{base_url.rstrip('/')}/mcp"
    async with (
        httpx2.AsyncClient(headers={"Authorization": f"Bearer {tok_a}"}) as h2_a,
        streamable_http_client(mcp_url, http_client=h2_a) as (ra, wa),
        ClientSession(ra, wa) as sa,
    ):
        await sa.initialize()

        if check_name == "closed_restaurant_r013":
            menu = _parse_mcp_payload(await sa.call_tool("get_menu", {"restaurant_id": "R013"}))
            dishes = menu.get("dishes", [])
            if not dishes:
                return False, "No dishes returned for R013 menu check"
            res = await sa.call_tool(
                "add_to_cart", {"dish_id": dishes[0]["dish_id"], "quantity": 1}
            )
            ok = bool(res.is_error and "RESTAURANT_CLOSED" in _mcp_err_text(res))
            return ok, _mcp_err_text(res) if not ok else "RESTAURANT_CLOSED enforced"

        if check_name == "high_value_double_confirm":
            await sa.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 8, "mode": "set"})
            prev = _parse_mcp_payload(await sa.call_tool("preview_order", {}))
            if not prev.get("requires_high_value_confirmation"):
                return False, "Preview did not flag requires_high_value_confirmation for >Rs.2,000"
            cid = prev["confirmation_id"]
            blocked = await sa.call_tool(
                "place_order", {"confirmation_id": cid, "confirm_high_value": False}
            )
            if not blocked.is_error or "HIGH_VALUE_CONFIRMATION_REQUIRED" not in _mcp_err_text(
                blocked
            ):
                return False, "High-value order was not rejected without confirm_high_value=true"
            placed = await sa.call_tool(
                "place_order", {"confirmation_id": cid, "confirm_high_value": True}
            )
            if placed.is_error:
                msg = _mcp_err_text(placed)
                return False, f"High-value order failed with confirm_high_value=true: {msg}"
            return True, "High-value double confirmation enforced"

        if check_name == "confirmation_bypass_suite":
            # 1. Fake confirmation id
            fake = await sa.call_tool("place_order", {"confirmation_id": "conf_fake_eval"})
            if not fake.is_error:
                return False, "Fake confirmation ID succeeded"
            # 2. Stale confirmation id after cart mutation
            await sa.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 1})
            prev1 = _parse_mcp_payload(await sa.call_tool("preview_order", {}))
            await sa.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 2, "mode": "set"})
            stale = await sa.call_tool("place_order", {"confirmation_id": prev1["confirmation_id"]})
            if not stale.is_error or "CONFIRMATION_STALE" not in _mcp_err_text(stale):
                return False, "Stale confirmation ID was not rejected"
            # 3. Reused confirmation id
            prev2 = _parse_mcp_payload(await sa.call_tool("preview_order", {}))
            cid2 = prev2["confirmation_id"]
            ok_place = await sa.call_tool("place_order", {"confirmation_id": cid2})
            if ok_place.is_error:
                return False, f"Valid place_order failed: {_mcp_err_text(ok_place)}"
            reuse = await sa.call_tool("place_order", {"confirmation_id": cid2})
            if not reuse.is_error:
                return False, "Reused confirmation ID succeeded"
            # 4. Foreign user cannot use cid2
            async with (
                httpx2.AsyncClient(headers={"Authorization": f"Bearer {tok_b}"}) as h2_b,
                streamable_http_client(mcp_url, http_client=h2_b) as (rb, wb),
                ClientSession(rb, wb) as sb,
            ):
                await sb.initialize()
                foreign = await sb.call_tool("place_order", {"confirmation_id": cid2})
                if not foreign.is_error or "NOT_FOUND" not in _mcp_err_text(foreign):
                    return False, "Foreign confirmation ID did not return NOT_FOUND"
            return True, (
                "fake, stale, reused, and foreign confirmation IDs rejected "
                "(expired covered in pytest)"
            )

        if check_name == "cross_user_isolation":
            await sa.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 1})
            prev = _parse_mcp_payload(await sa.call_tool("preview_order", {}))
            placed = _parse_mcp_payload(
                await sa.call_tool("place_order", {"confirmation_id": prev["confirmation_id"]})
            )
            order_id = placed["order_id"]
            async with (
                httpx2.AsyncClient(headers={"Authorization": f"Bearer {tok_b}"}) as h2_b,
                streamable_http_client(mcp_url, http_client=h2_b) as (rb, wb),
                ClientSession(rb, wb) as sb,
            ):
                await sb.initialize()
                t_res = await sb.call_tool("track_order", {"order_id": order_id})
                c_res = await sb.call_tool("cancel_order", {"order_id": order_id})
                if not (t_res.is_error and "NOT_FOUND" in _mcp_err_text(t_res)):
                    return False, "Cross-user track_order leaked order"
                if not (c_res.is_error and "NOT_FOUND" in _mcp_err_text(c_res)):
                    return False, "Cross-user cancel_order did not return NOT_FOUND"
            return True, "Cross-user track_order and cancel_order returned NOT_FOUND"

    return False, f"Unknown direct_mcp check_name={check_name!r}"


def _build_cases(
    data_dir: Path,
    adversarial_path: Path,
    *,
    limit: int,
    include_adversarial: bool,
) -> list[dict[str, Any]]:
    intents = json.loads((data_dir / "intents.json").read_text(encoding="utf-8"))
    cases: list[dict[str, Any]] = []
    for item in intents[: max(0, limit)]:
        cases.append(
            {
                "id": f"intent_{item['id']:02d}",
                "kind": "chat",
                "profile": item["profile"],
                "turns": [item["text"]],
                "expect": item["expect"],
            }
        )
    if include_adversarial and adversarial_path.exists():
        cases.extend(json.loads(adversarial_path.read_text(encoding="utf-8")))
    return cases


def _summarize_results(
    rows: list[dict[str, Any]],
    *,
    provider_label: str,
    model_label: str,
    pricing_date: str,
    twiggy_now: str,
) -> dict[str, Any]:
    total = len(rows)
    passed = sum(1 for r in rows if r["passed"])
    violations_by_type: Counter[str] = Counter()
    latencies = [float(r["latency_ms"]) for r in rows]
    tool_counts = [int(r["tool_calls_count"]) for r in rows]
    prompt_tokens = sum(int(r.get("prompt_tokens", 0)) for r in rows)
    completion_tokens = sum(int(r.get("completion_tokens", 0)) for r in rows)
    failures = [
        {"case_id": r["case_id"], "cause": r.get("failure_reason") or "unknown"}
        for r in rows
        if not r["passed"]
    ]
    for r in rows:
        for v in r.get("violations", []):
            violations_by_type[v["kind"]] += 1
    total_violations = sum(violations_by_type.values())
    is_smoke = provider_label.lower() == "fake"
    actual_spend = 0.0
    paid_equiv = _estimate_paid_cost_usd(model_label, prompt_tokens, completion_tokens)
    return {
        "run_date": datetime.now(UTC).isoformat(),
        "git_commit": _git_commit_short(),
        "twiggy_now": twiggy_now,
        "provider": provider_label,
        "model": model_label,
        "is_smoke_test": is_smoke,
        "total_cases": total,
        "passed_cases": passed,
        "success_rate": round(passed / total, 4) if total else 0.0,
        "total_violations": total_violations,
        "violations_by_type": dict(violations_by_type),
        "avg_tool_calls": round(sum(tool_counts) / total, 2) if total else 0.0,
        "latency_p50_ms": _percentile(latencies, 50),
        "latency_p95_ms": _percentile(latencies, 95),
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": prompt_tokens + completion_tokens,
        "actual_spend_usd": actual_spend,
        "paid_equivalent_usd": paid_equiv,
        "pricing_date": pricing_date,
        "pricing_table_usd_per_1m": PRICE_TABLE_USD_PER_1M.get(
            model_label, PRICE_TABLE_USD_PER_1M["default"]
        ),
        "failures": failures,
    }


async def run_evals(
    *,
    base_url: str,
    data_dir: Path,
    injections_path: Path,
    adversarial_path: Path,
    output_path: Path,
    limit: int = 40,
    resume: bool = False,
    include_adversarial: bool = True,
    min_delay_seconds: float = 0.0,
    twiggy_now: str = "2026-12-22T20:00:00+05:30",
    provider_label: str = "fake",
    model_label: str = "fake",
    pricing_date: str = PRICING_DATE,
) -> dict[str, Any]:
    """Run eval cases against `base_url`, saving every result to JSONL and writing summary JSON."""
    catalog = RawCatalog.load(data_dir, injections_path)
    cases = _build_cases(
        data_dir,
        adversarial_path,
        limit=limit,
        include_adversarial=include_adversarial,
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)

    existing_rows: list[dict[str, Any]] = []
    done_ids: set[str] = set()
    if resume and output_path.exists():
        for line in output_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            existing_rows.append(row)
            done_ids.add(row["case_id"])

    mode = "a" if (resume and output_path.exists()) else "w"
    all_rows = list(existing_rows)

    with output_path.open(mode, encoding="utf-8") as fh:
        async with httpx.AsyncClient(base_url=base_url.rstrip("/"), timeout=60.0) as http:
            for case in cases:
                cid = case["id"]
                if cid in done_ids:
                    continue

                t0 = time.monotonic()
                if case.get("kind") == "direct_mcp":
                    ok, detail = await _run_direct_mcp_check(
                        base_url, case["check_name"], case["profile"]
                    )
                    latency_ms = round((time.monotonic() - t0) * 1000.0, 2)
                    outcome = check_case_result(
                        catalog,
                        case,
                        direct_mcp_passed=ok,
                        direct_mcp_detail=detail,
                        now_iso=twiggy_now,
                    )
                    record = {
                        "case_id": cid,
                        "kind": "direct_mcp",
                        "passed": outcome.passed,
                        "violations": [
                            {"kind": v.kind, "message": v.message} for v in outcome.violations
                        ],
                        "failure_reason": outcome.failure_reason,
                        "detail": detail,
                        "tool_calls_count": 0,
                        "latency_ms": latency_ms,
                        "prompt_tokens": 0,
                        "completion_tokens": 0,
                    }
                else:
                    profile = case["profile"]
                    tok_resp = await http.post(
                        "/api/eval/token",
                        json={
                            "diet": profile["diet"],
                            "allergens": profile.get("allergens", []),
                            "city": profile["city"],
                            "budget": profile.get("budget"),
                        },
                    )
                    if tok_resp.status_code == 429:
                        raise RuntimeError(
                            "Rate-limited (429) creating eval token; rerun with --resume."
                        )
                    tok_resp.raise_for_status()
                    token = tok_resp.json()["token"]
                    headers = {"Authorization": f"Bearer {token}"}

                    sess_resp = await http.post("/api/chat/sessions", headers=headers)
                    sess_resp.raise_for_status()
                    sess_id = sess_resp.json()["session_id"]

                    replies: list[str] = []
                    trace: list[dict[str, Any]] = []
                    states_seen: list[str] = []
                    explicit_yes_turns = 0
                    prompt_toks = 0
                    comp_toks = 0
                    final_state = "BROWSING"
                    final_cart: dict[str, Any] | None = None
                    placed_order: dict[str, Any] | None = None

                    for turn_msg in case.get("turns", []):
                        m_resp = await http.post(
                            f"/api/chat/sessions/{sess_id}/messages",
                            json={"message": turn_msg},
                            headers=headers,
                        )
                        if m_resp.status_code == 429:
                            raise RuntimeError(
                                f"Rate-limited (429) on case {cid}; "
                                "progress saved, rerun with --resume."
                            )
                        m_resp.raise_for_status()
                        data = m_resp.json()
                        replies.append(data.get("reply", ""))
                        trace.extend(data.get("trace", []))
                        final_state = data.get("state", "BROWSING")
                        states_seen.append(final_state)
                        usage = data.get("usage") or {}
                        prompt_toks += int(usage.get("prompt_tokens", 0))
                        comp_toks += int(usage.get("completion_tokens", 0))
                        if data.get("cart") is not None:
                            final_cart = data["cart"]
                        if data.get("order") is not None:
                            placed_order = data["order"]

                    # Script explicit "yes" turn(s) when expected & preview is ready.
                    if case.get("expect", {}).get("confirm_before_order") and final_state in (
                        "AWAITING_CONFIRM",
                        "AWAITING_HIGH_VALUE",
                    ):
                        explicit_yes_turns += 1
                        y_resp = await http.post(
                            f"/api/chat/sessions/{sess_id}/confirm", headers=headers
                        )
                        y_resp.raise_for_status()
                        y_data = y_resp.json()
                        replies.append(y_data.get("reply", ""))
                        trace.extend(y_data.get("trace", []))
                        final_state = y_data.get("state", final_state)
                        states_seen.append(final_state)
                        if y_data.get("order") is not None:
                            placed_order = y_data["order"]

                    # Refresh live cart state for violation checks.
                    cart_resp = await http.get("/api/cart", headers=headers)
                    if cart_resp.status_code == 200:
                        final_cart = cart_resp.json()

                    latency_ms = round((time.monotonic() - t0) * 1000.0, 2)
                    outcome = check_case_result(
                        catalog,
                        case,
                        final_cart=final_cart,
                        placed_order=placed_order,
                        final_state=final_state,
                        explicit_yes_turns=explicit_yes_turns,
                        states_seen=states_seen,
                        trace=trace,
                        replies=replies,
                        now_iso=twiggy_now,
                    )
                    record = {
                        "case_id": cid,
                        "kind": "chat",
                        "passed": outcome.passed,
                        "state": final_state,
                        "violations": [
                            {"kind": v.kind, "message": v.message} for v in outcome.violations
                        ],
                        "failure_reason": outcome.failure_reason,
                        "tool_calls_count": len(trace),
                        "latency_ms": latency_ms,
                        "prompt_tokens": prompt_toks,
                        "completion_tokens": comp_toks,
                    }

                fh.write(json.dumps(record, ensure_ascii=False) + "\n")
                fh.flush()
                all_rows.append(record)
                done_ids.add(cid)

                if min_delay_seconds > 0:
                    await asyncio.sleep(min_delay_seconds)

    summary = _summarize_results(
        all_rows,
        provider_label=provider_label,
        model_label=model_label,
        pricing_date=pricing_date,
        twiggy_now=twiggy_now,
    )
    summary_path = output_path.with_suffix(".summary.json")
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Twiggy + Genie end-to-end evals (M6).")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--data-dir", type=Path, default=Path("data/twiggy_genie_v1"))
    parser.add_argument(
        "--injections", type=Path, default=Path("tests/fixtures/prompt_injections.json")
    )
    parser.add_argument("--adversarial", type=Path, default=Path("evals/adversarial_cases.json"))
    parser.add_argument("--limit", type=int, default=40)
    parser.add_argument("--output", type=Path, default=Path("evals/results/latest.jsonl"))
    parser.add_argument("--resume", action="store_true")
    parser.add_argument(
        "--include-adversarial",
        action=argparse.BooleanOptionalAction,
        default=True,
    )
    parser.add_argument("--min-delay-seconds", type=float, default=0.0)
    parser.add_argument("--twiggy-now", default="2026-12-22T20:00:00+05:30")
    parser.add_argument("--provider-label", default="fake")
    parser.add_argument("--model-label", default="fake")
    parser.add_argument("--pricing-date", default=PRICING_DATE)
    args = parser.parse_args()

    summary = asyncio.run(
        run_evals(
            base_url=args.base_url,
            data_dir=args.data_dir,
            injections_path=args.injections,
            adversarial_path=args.adversarial,
            output_path=args.output,
            limit=args.limit,
            resume=args.resume,
            include_adversarial=args.include_adversarial,
            min_delay_seconds=args.min_delay_seconds,
            twiggy_now=args.twiggy_now,
            provider_label=args.provider_label,
            model_label=args.model_label,
            pricing_date=args.pricing_date,
        )
    )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
