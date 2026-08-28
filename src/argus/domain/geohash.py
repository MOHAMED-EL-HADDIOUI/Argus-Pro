"""Pure-Python geohash: encode, bbox, adjacent cells, distance helpers.

Geohash precision used by ARGUS:
  * precision 5 (~4.9 km x 4.9 km)  -> claim identity bucket
  * precision 6 (~1.2 km x 0.6 km)  -> hotspot clustering / contradiction search
"""

from __future__ import annotations

import math

_BASE32 = "0123456789bcdefghjkmnpqrstuvwxyz"

# Haversine earth radius in km
_EARTH_RADIUS_KM = 6371.0088


def _encode_bits(lat: float, lon: float, n_bits: int) -> list[int]:
    """Interleave lon/lat bits by binary subdivision of the world cell."""
    lat_lo, lat_hi = -90.0, 90.0
    lon_lo, lon_hi = -180.0, 180.0
    bits: list[int] = []
    even = True
    while len(bits) < n_bits:
        lo, hi, value = (lon_lo, lon_hi, lon) if even else (lat_lo, lat_hi, lat)
        mid = (lo + hi) / 2
        if value >= mid:
            bits.append(1)
            if even:
                lon_lo = mid
            else:
                lat_lo = mid
        else:
            bits.append(0)
            if even:
                lon_hi = mid
            else:
                lat_hi = mid
        even = not even
    return bits


def _bits_to_str(bits: list[int]) -> str:
    chars: list[str] = []
    for i in range(0, len(bits), 5):
        chunk = bits[i : i + 5]
        value = 0
        for bit in chunk:
            value = (value << 1) | bit
        chars.append(_BASE32[value])
    return "".join(chars)


def encode(lat: float, lon: float, precision: int = 5) -> str:
    """Encode a latitude/longitude to a geohash string."""
    if precision < 1 or precision > 12:
        raise ValueError("precision must be in [1, 12]")
    if not -90.0 <= lat <= 90.0:
        raise ValueError("latitude out of range")
    if not -180.0 <= lon <= 180.0:
        raise ValueError("longitude out of range")
    return _bits_to_str(_encode_bits(lat, lon, precision * 5))


def bbox(geohash: str) -> tuple[float, float, float, float]:
    """Decode to (lat_min, lat_max, lon_min, lon_max)."""
    lat_lo, lat_hi = -90.0, 90.0
    lon_lo, lon_hi = -180.0, 180.0
    even = True
    for ch in geohash.lower():
        idx = _BASE32.index(ch)
        for shift in range(4, -1, -1):
            bit = (idx >> shift) & 1
            if even:
                mid = (lon_lo + lon_hi) / 2
                if bit:
                    lon_lo = mid
                else:
                    lon_hi = mid
            else:
                mid = (lat_lo + lat_hi) / 2
                if bit:
                    lat_lo = mid
                else:
                    lat_hi = mid
            even = not even
    return lat_lo, lat_hi, lon_lo, lon_hi


def center(geohash: str) -> tuple[float, float]:
    lat_lo, lat_hi, lon_lo, lon_hi = bbox(geohash)
    return (lat_lo + lat_hi) / 2, (lon_lo + lon_hi) / 2


def adjacent(geohash: str, direction: str) -> str:
    """Return the neighbouring cell in direction n/s/e/w."""
    table = {
        "n": {
            "even": "p0r21436x8zb9dcf5h7kjnmqesgutwvy",
            "odd": "bc01fg45238967deuvhjyznpkmstqrwx",
        },
        "s": {
            "even": "14365h7k9dcfesgujnmqp0r2twvyx8zb",
            "odd": "238967debc01fg45kmstqrwxuvhjyznp",
        },
        "e": {
            "even": "bc01fg45238967deuvhjyznpkmstqrwx",
            "odd": "p0r21436x8zb9dcf5h7kjnmqesgutwvy",
        },
        "w": {
            "even": "238967debc01fg45kmstqrwxuvhjyznp",
            "odd": "14365h7k9dcfesgujnmqp0r2twvyx8zb",
        },
    }
    borders = {
        "n": "prxz",
        "s": "028b",
        "e": "bcfguvyz",
        "w": "0145hjnp",
    }
    geohash = geohash.lower()
    if not geohash:
        raise ValueError("empty geohash")
    direction = direction.lower()
    if direction not in table:
        raise ValueError("direction must be one of n/s/e/w")

    last_ch = geohash[-1]
    parent = geohash[:-1]
    typ = "even" if len(geohash) % 2 == 1 else "odd"
    if last_ch in borders[direction]:
        parent = adjacent(parent, direction) if parent else ""
    idx = table[direction][typ].index(last_ch)
    return parent + _BASE32[idx]


def neighbors(geohash: str) -> set[str]:
    """The 8 surrounding cells (excluding the cell itself)."""
    result = set()
    for d in ("n", "s", "e", "w"):
        try:
            result.add(adjacent(geohash, d))
        except ValueError:  # pragma: no cover - only at world edge
            continue
    for d1, d2 in (("n", "e"), ("n", "w"), ("s", "e"), ("s", "w")):
        try:
            result.add(adjacent(adjacent(geohash, d1), d2))
        except ValueError:  # pragma: no cover
            continue
    result.discard("")
    return result


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in kilometres."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlmb = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlmb / 2) ** 2
    return 2 * _EARTH_RADIUS_KM * math.asin(math.sqrt(a))
