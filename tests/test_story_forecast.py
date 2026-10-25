"""A story pauses past what 9 in 10 similar deliveries cost here (the 90th percentile)."""

from __future__ import annotations

from loompa.finance.story_cap import predict


def done(sid: str, cost: float, kind: str = "code", complexity: str = "SIMPLE") -> dict:
    return {
        "id": sid,
        "cost_usd": cost,
        "updated_at": sid,
        "state": {"kind": kind, "complexity": complexity},
    }


def test_the_limit_comes_from_similar_deliveries_and_falls_back_to_the_cap():
    rows = [done(f"S-{i:02d}", c) for i, c in enumerate([0.1, 0.12, 0.08, 0.1, 0.11, 0.09, 0.1, 0.1, 0.09, 0.11, 5.0])]
    rows += [done(f"B-{i}", 3.0, complexity="COMPLEX") for i in range(10)]
    small = predict(rows, "code", "SIMPLE", cap=1.0)
    assert small.basis == "kind" and small.stories == 11
    assert small.limit < 0.2  # one US$ 5 outlier does not lift the limit (p90 = 0.12)
    big = predict(rows, "code", "COMPLEX", cap=1.0)
    assert abs(big.typical - 3.0) < 1e-6  # a refactor's usual cost is not a small fix's
    assert predict(rows[:9], "code", "SIMPLE", cap=1.0).basis == "cap"  # too few: the fixed cap
    other = predict(rows, "docs", "SIMPLE", cap=1.0)
    assert other.basis == "complexity"  # no docs delivered: the same size stands in


def test_the_founder_picks_how_often_a_story_pauses():
    rows = [done(f"S-{i:02d}", float(i + 1)) for i in range(20)]  # US$ 1 .. 20
    p80 = predict(rows, "code", "SIMPLE", cap=1.0, q=0.8).limit
    p95 = predict(rows, "code", "SIMPLE", cap=1.0, q=0.95).limit
    assert p80 < predict(rows, "code", "SIMPLE", cap=1.0).limit < p95
