"""Haversine distance and delivery ETA estimation."""

import math

EARTH_RADIUS_KM = 6371.0


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Compute great-circle distance in kilometers between two WGS-84 points."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    return EARTH_RADIUS_KM * 2.0 * math.asin(math.sqrt(min(1.0, a)))


def estimate_eta_minutes(
    prep_minutes: int,
    distance_km: float,
    *,
    speed_kmh: float = 20.0,
) -> int:
    """ETA = prep_minutes + travel time at configured average speed, rounded up to whole min."""
    if speed_kmh <= 0:
        raise ValueError(f"speed_kmh must be positive, got {speed_kmh}")
    if prep_minutes < 0:
        raise ValueError(f"prep_minutes must be non-negative, got {prep_minutes}")
    travel_minutes = (max(0.0, distance_km) / speed_kmh) * 60.0
    return int(math.ceil(prep_minutes + travel_minutes))
