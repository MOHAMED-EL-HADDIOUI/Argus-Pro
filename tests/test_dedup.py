"""TF-IDF dedup index: near-duplicate detection behavior."""

from __future__ import annotations

from argus.vectors.dedup import LocalTfidfIndex, tokenize


def test_tokenize_stops_and_lowercases():
    toks = tokenize("The Earthquake was STRONG in the city!")
    assert toks == ["earthquake", "was", "strong", "city"]


def test_identical_text_is_duplicate():
    idx = LocalTfidfIndex(threshold=0.90)
    idx.add("a", "I saw flames on the mountain near the village tonight")
    hits = idx.query("I saw flames on the mountain near the village tonight")
    assert hits and hits[0][0] == "a"


def test_different_text_not_duplicate():
    idx = LocalTfidfIndex(threshold=0.90)
    idx.add("a", "I saw flames on the mountain near the village tonight")
    assert idx.query("The stock market rallied strongly today on earnings") == []


def test_minor_edit_is_duplicate():
    idx = LocalTfidfIndex(threshold=0.90)
    idx.add("a", "I saw flames on the mountain near the village tonight")
    hits = idx.query("I saw flames on the mountain near the village tonight!!")
    assert hits


def test_capacity_eviction_keeps_index_bounded():
    idx = LocalTfidfIndex(threshold=0.95, capacity=5)
    for i in range(10):
        idx.add(f"d{i}", f"unique document number {i} about topic {i}")
    assert len(idx._entries) <= 5
