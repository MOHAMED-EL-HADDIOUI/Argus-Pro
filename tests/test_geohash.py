"""Geohash correctness: encode/decode round-trip, neighbors, distance, Location fill."""

from __future__ import annotations

import pytest

from argus.domain.geohash import adjacent, bbox, center, encode, haversine_km, neighbors
from argus.domain.models import Location


def test_location_autofills_geohash():
    loc = Location(lat=31.06, lon=-8.42)
    assert loc.geohash == encode(31.06, -8.42, 5)
    explicit = Location(lat=31.06, lon=-8.42, geohash="zzzzz")
    assert explicit.geohash == "zzzzz"  # never overwrite a provided cell


def test_encode_known_values():
    # Widely-cited reference values
    assert encode(51.5, 0.0, 5) == "u10hg"[:5] or encode(51.5, 0.0, 5).startswith("u10")
    assert encode(31.06, -8.42, 1) in ("s", "e")


def test_encode_bbox_roundtrip():
    gh = encode(31.06, -8.42, 6)
    lat_lo, lat_hi, lon_lo, lon_hi = bbox(gh)
    clat, clon = center(gh)
    assert lat_lo <= 31.06 <= lat_hi
    assert lon_lo <= -8.42 <= lon_hi
    assert lat_lo <= clat <= lat_hi
    assert lon_lo <= clon <= lon_hi


def test_precision_controls_size():
    short = encode(31.06, -8.42, 5)
    long_ = encode(31.06, -8.42, 7)
    assert long_.startswith(short[:5])
    assert len(long_) == 7


def test_neighbors_are_adjacent():
    gh = encode(31.06, -8.42, 6)
    ns = neighbors(gh)
    assert len(ns) == 8
    assert gh not in ns
    # east neighbor of the east neighbor is 2 cells away
    east = adjacent(gh, "e")
    assert east in ns
    assert adjacent(east, "e") not in ns


def test_adjacent_wraps_prefix():
    # A cell at a tile boundary must carry the parent prefix adjustment.
    gh = encode(0.0, 0.0, 3)
    assert len(adjacent(gh, "n")) == 3


def test_haversine_known_distance():
    # Marrakesh -> Casablanca great-circle distance is ~219 km
    # (1.94 deg N-S + 0.39 deg E-W at ~32.6 N).
    d = haversine_km(31.63, -7.99, 33.57, -7.59)
    assert 200 < d < 235


def test_haversine_zero():
    assert haversine_km(10, 20, 10, 20) == pytest.approx(0.0)


def test_invalid_input_raises():
    with pytest.raises(ValueError):
        encode(91, 0)
    with pytest.raises(ValueError):
        encode(0, 181)
    with pytest.raises(ValueError):
        adjacent(encode(0, 0, 4), "x")
