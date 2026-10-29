"""A story pauses past what 9 in 10 similar deliveries cost here (the 90th percentile)."""

from __future__ import annotations

from loompa.finance.story_cap import predict
from test_engine import factory  # noqa: F401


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


def test_each_grant_reaches_further_and_a_story_back_from_the_backlog_starts_from_its_spend():
    """SP-030B stopped seven times at the same limit; SF-036 and SF-038 came back to a sprint
    carrying the spend of the one before (SP-031)."""
    from loompa.engine.state import StoryState
    from loompa.finance.story_cap import CAP_GRANTS_KEY, cap_limit

    st = StoryState(story_id="S-1", title="t")
    assert cap_limit(2.0, st) == 2.0
    st.extra[CAP_GRANTS_KEY] = 2
    assert cap_limit(2.0, st) == 6.0


async def test_back_to_the_backlog_the_spend_so_far_becomes_the_cap_base(factory, monkeypatch):  # noqa: F811
    from loompa.finance import story_cap

    monkeypatch.setattr(story_cap, "story_spent", lambda ctx, sid: 3.25)
    from loompa.engine import load_state
    from loompa.engine.graph import back_to_backlog
    from loompa.finance.story_cap import CAP_BASE_KEY, CAP_GRANTS_KEY
    from test_engine import make_ctx, seed_story

    ctx = make_ctx(factory)
    sid = seed_story(ctx, "Tela de boas-vindas")
    state = load_state(ctx, sid)
    state.extra[CAP_GRANTS_KEY] = 2
    state.founder_notes = [
        "Antes das telas: Onde a tela aparece? → Por cima do aparelho",
        "Créditos e rota ajustados (tudo pela OpenRouter agora). Pode tentar de novo.",
        "Permitir que a equipe releia esses quatro arquivos e termine os testes nesta tarefa",
        "Faça também dentro desta história: escolher no primeiro ovo",
    ]
    back_to_backlog(ctx, state)
    assert state.extra[CAP_BASE_KEY] == 3.25 and CAP_GRANTS_KEY not in state.extra
    # SP-032: what got a run going leaves with the run; the product decisions stay
    assert [n[:11] for n in state.founder_notes] == ["Antes das t", "Faça também"]
    await ctx.aclose()


def test_the_time_a_story_runs_is_forecast_like_its_cost_and_has_no_limit_without_history():
    from loompa.finance.story_cap import predict_time

    rows = [done(f"S-{i:02d}", 0.0) for i in range(12)]
    busy = {f"S-{i:02d}": 60_000.0 * (i + 1) for i in range(12)}  # 1 .. 12 minutes
    f = predict_time(rows, busy, "code", "SIMPLE", skip="S-11")
    assert f.basis == "kind" and f.stories == 11
    assert f.limit > f.typical > 0  # past the 90th percentile is dearer than the typical run
    assert predict_time(rows[:5], busy, "code", "SIMPLE").limit == 0  # too few: nothing to measure
