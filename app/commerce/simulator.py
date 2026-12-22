"""Time-based order lifecycle simulator (no background tasks needed)."""

import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

ORDER_STAGES: tuple[str, ...] = (
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED",
)
CANCELLABLE_STATUSES: frozenset[str] = frozenset({"PLACED", "ACCEPTED"})


@dataclass(frozen=True)
class TimelineStep:
    status: str
    at: str
    completed: bool


@dataclass(frozen=True)
class SimulatedOrderState:
    status: str
    timeline: tuple[TimelineStep, ...]
    eta_remaining_minutes: int


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def stage_offsets_seconds(eta_minutes: int, *, sim_speed: float = 1.0) -> dict[str, float]:
    """Compute cumulative elapsed seconds from `placed_at` for each order stage."""
    speed = sim_speed if sim_speed > 0 else 1.0
    total_sec = max(eta_minutes, 15) * 60.0
    raw = {
        "PLACED": 0.0,
        "ACCEPTED": 60.0,
        "PREPARING": 180.0,
        "OUT_FOR_DELIVERY": min(total_sec * 0.6, max(240.0, total_sec - 300.0)),
        "DELIVERED": total_sec,
    }
    return {stage: offset / speed for stage, offset in raw.items()}


def compute_order_state(
    *,
    placed_at: datetime,
    current_status: str,
    eta_minutes: int,
    now: datetime,
    sim_speed: float = 1.0,
    cancelled_at: datetime | None = None,
) -> SimulatedOrderState:
    """Derive current order status, timeline, and remaining ETA from elapsed time."""
    placed_utc = _ensure_utc(placed_at)
    now_utc = _ensure_utc(now)
    offsets = stage_offsets_seconds(eta_minutes, sim_speed=sim_speed)

    if current_status == "CANCELLED":
        cancel_iso = _ensure_utc(cancelled_at or now_utc).isoformat()
        timeline = (
            TimelineStep(status="PLACED", at=placed_utc.isoformat(), completed=True),
            TimelineStep(status="CANCELLED", at=cancel_iso, completed=True),
        )
        return SimulatedOrderState(
            status="CANCELLED",
            timeline=timeline,
            eta_remaining_minutes=0,
        )

    elapsed = max(0.0, (now_utc - placed_utc).total_seconds())
    computed_status = "PLACED"
    for stage in ORDER_STAGES:
        if elapsed >= offsets[stage]:
            computed_status = stage

    timeline = tuple(
        TimelineStep(
            status=stage,
            at=(placed_utc + timedelta(seconds=offsets[stage])).isoformat(),
            completed=elapsed >= offsets[stage],
        )
        for stage in ORDER_STAGES
    )

    if computed_status == "DELIVERED":
        remaining_min = 0
    else:
        remaining_sec = max(0.0, offsets["DELIVERED"] - elapsed)
        speed = sim_speed if sim_speed > 0 else 1.0
        # Report remaining delivery minutes scaled back to real/simulated clock cleanly.
        remaining_min = int(math.ceil((remaining_sec * speed) / 60.0))

    return SimulatedOrderState(
        status=computed_status,
        timeline=timeline,
        eta_remaining_minutes=remaining_min,
    )
