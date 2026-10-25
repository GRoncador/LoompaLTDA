"""A story pauses past what stories like it cost here (mean + 2 sd of the log), not a fixed cap."""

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
    rows = [done(f"S-{i:02d}", c) for i, c in enumerate([0.1, 0.12, 0.08, 0.1, 0.11, 0.09])]
    rows += [done(f"B-{i}", 3.0, complexity="COMPLEX") for i in range(6)]
    small = predict(rows, "code", "SIMPLE", cap=1.0)
    assert small.basis == "kind" and small.stories == 6
    assert 0.09 < small.typical < 0.11 and small.typical < small.limit < 0.2
    big = predict(rows, "code", "COMPLEX", cap=1.0)
    assert abs(big.typical - 3.0) < 1e-6  # a refactor's usual cost is not a small fix's
    assert predict(rows[:3], "code", "SIMPLE", cap=1.0).basis == "cap"  # too few: the fixed cap
    other = predict(rows, "docs", "SIMPLE", cap=1.0)
    assert other.basis == "complexity"  # no docs delivered: the same size stands in
