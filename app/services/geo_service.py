"""Geo utilities: bounding-box parsing, Haversine distance, geohash, pin color."""

from __future__ import annotations

import math

from app.models import Charger, ChargerStatus

_BASE32 = "0123456789bcdefghjkmnpqrstuvwxyz"


def encode_geohash(lat: float, lng: float, precision: int = 5) -> str:
    lat_interval = [-90.0, 90.0]
    lng_interval = [-180.0, 180.0]
    geohash: list[str] = []
    bits = [16, 8, 4, 2, 1]
    bit = 0
    ch = 0
    even = True

    while len(geohash) < precision:
        if even:
            mid = (lng_interval[0] + lng_interval[1]) / 2
            if lng >= mid:
                ch |= bits[bit]
                lng_interval[0] = mid
            else:
                lng_interval[1] = mid
        else:
            mid = (lat_interval[0] + lat_interval[1]) / 2
            if lat >= mid:
                ch |= bits[bit]
                lat_interval[0] = mid
            else:
                lat_interval[1] = mid
        even = not even
        if bit < 4:
            bit += 1
        else:
            geohash.append(_BASE32[ch])
            bit = 0
            ch = 0
    return "".join(geohash)


def parse_bbox(bbox: str) -> tuple[float, float, float, float]:
    """Parse 'min_lng,min_lat,max_lng,max_lat' into floats."""
    parts = [p.strip() for p in bbox.split(",")]
    if len(parts) != 4:
        raise ValueError("bbox must be 'min_lng,min_lat,max_lng,max_lat'")
    min_lng, min_lat, max_lng, max_lat = (float(x) for x in parts)
    if not (-180 <= min_lng <= max_lng <= 180 and -90 <= min_lat <= max_lat <= 90):
        raise ValueError("Invalid bbox coordinate bounds")
    return min_lng, min_lat, max_lng, max_lat


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    return round(2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a)), 2)


def resolve_pin_color(chargers: list[Charger]) -> str:
    """Color code matching the Round 1 UI spec: GREEN / AMBER / RED / GREY."""
    if not chargers:
        return "GREY"
    statuses = {c.status for c in chargers}
    if ChargerStatus.AVAILABLE.value in statuses:
        return "GREEN"
    if ChargerStatus.CHARGING.value in statuses or ChargerStatus.SUSPECTED_FAULT.value in statuses:
        return "AMBER"
    if ChargerStatus.RESERVED.value in statuses:
        return "GREY"
    return "RED"
