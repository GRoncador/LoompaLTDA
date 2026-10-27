"""ADR-0066: models rank by a cost per task learned from the API and the factory, and a trial slot
lets a promising model earn real data on the founder's go-ahead."""

from __future__ import annotations

import json

from loompa.comms import FounderAnswer
from loompa.config.schema import TrialSlot
from loompa.finance.house import HouseScore
from loompa.llm import task_cost, trial
from loompa.llm.aa_rank import hold, parse, rank
from test_aa_rank import RAW
from test_engine import factory, make_ctx  # noqa: F401, F811


def test_one_factor_per_cluster_corrects_what_the_api_estimate_misses():
    # every measured model costs ~1.6x its API estimate: one factor fixes all of them
    cal = task_cost.calibrate([(1.6, 1.0), (3.3, 2.0), (0.8, 0.5)])
    assert 1.55 < cal.factor < 1.65 and cal.error < 0.05 and cal.models == 3
    assert task_cost.calibrate([]).error == task_cost.DEFAULT_ERROR  # nothing measured yet


def test_the_estimate_moves_from_the_api_to_the_factory_as_calls_come_in():
    st = task_cost.stats([])
    cal = task_cost.Calibration(factor=1.0, error=0.4)
    api = task_cost.per_unit("strategy", 1.0, st, cal)
    assert api.basis == "api" and api.weight == 0 and api.error == 0.4
    few = task_cost.per_unit("strategy", 1.0, st, cal, task_cost.Record(0.05, 0, 10))
    many = task_cost.per_unit("strategy", 1.0, st, cal, task_cost.Record(5.0, 0, 1000))
    assert api.usd > few.usd > many.usd and abs(many.usd - 0.005) / 0.005 < 0.2
    assert many.basis == "real" and many.error < few.error < api.error  # the range narrows
    # engineering counts per delivered task: a model that loops needs more calls per task
    looping = task_cost.Record(10.0, 0, 1000, unit_calls=1000, done=20)  # 50 calls a task
    terse = task_cost.Record(10.0, 0, 1000, unit_calls=1000, done=100)  # 10 calls a task
    a = task_cost.per_unit("engineering", 1.0, st, cal, looping)
    b = task_cost.per_unit("engineering", 1.0, st, cal, terse)
    assert a.usd > 2 * b.usd
    # the conversion is kept step by step for the founder's hover, and multiplies out
    c = a.chain
    assert c["real_cpt"] == 50 and c["hub_cpt"] == round(st.calls_per_task, 1)
    assert abs(c["call"] * c["cpt"] - a.usd) / a.usd < 0.01
    assert c["prior_call"] == round(1.0 * st.tokens["engineering"] / 1_000_000, 6)
    assert "cpt" not in many.chain and many.chain["real_calls"] == 1000


def test_the_house_moves_the_score_by_the_done_rate_as_steps_come_in():
    st = task_cost.stats(
        [HouseScore(role="worker", model="m", tasks=100, done=80, calls=1, cost_usd=1.0)]
    )
    assert st.done_rate["engineering"] == 0.8
    weak = task_cost.Record(steps=60, steps_done=24)  # 40% done against the hub's 80%
    score, w = task_cost.quality(70.0, "engineering", st, weak)
    assert score < 70 * 0.7 and w == 0.75
    assert task_cost.quality(70.0, "engineering", st, None) == (70.0, 0.0)


def test_every_priced_model_competes_and_tier_two_holds_inside_the_ranges():
    entries = parse(RAW)
    tc = task_cost.TaskCost
    costs = {
        "acme/big-max": tc(1.0, 0.1, 0.9),
        "acme/mid": tc(0.2, 0.4, 0.0),  # an API estimate competes, with its range
        "acme/cheap": tc(0.1, 0.4, 0.0),
        "acme/pricey": tc(9.0, 0.4, 0.0),
    }
    r = rank(entries, "engineering", costs=costs, ceiling_unit=1.25, unit="tarefa")
    assert "acme/pricey" not in [p.aa_id for p in r.tier1]
    assert "acme/mid" in [p.aa_id for p in r.tier2]
    mid = next(p for p in r.tier2 if p.aa_id == "acme/mid")
    assert mid.task_low < mid.task_usd < mid.task_high and mid.task_basis == "api"
    moved = rank(
        entries,
        "engineering",
        costs=costs,
        ceiling_unit=1.25,
        unit="tarefa",
        scores={"acme/mid": (0.5, 0.8)},
    )
    m = next(p for p in moved.tier1 if p.aa_id == "acme/mid")
    assert m.score_aa and m.score == round(m.score_aa * 0.5, 1) and m.quality_weight == 0.8


def test_tier_two_keeps_last_weeks_order_while_the_values_stay_inside_the_band():
    entries = {e.aa_id: e for e in parse(RAW)}
    a, b = (entries["acme/mid"], 10.0, 1.0, []), (entries["acme/cheap"], 10.0, 1.0, [])
    value = {"acme/mid": 100.0, "acme/cheap": 110.0}
    by = lambda x: value[x[0].aa_id]  # noqa: E731
    order = [b, a]
    assert hold(order, by, ["acme/mid", "acme/cheap"], 0.2)[0] is a  # 10% better: holds
    value["acme/cheap"] = 130.0
    assert hold(order, by, ["acme/mid", "acme/cheap"], 0.2)[0] is b  # 30% better: moves up


def test_the_trial_compares_each_pick_with_its_own_tiers_leader(factory):  # noqa: F811
    ctx = make_ctx(factory)
    cheap_call = {
        **_result()["profiles"][0]["tier2"][0],
        "openrouter_id": "acme/r",
        "task_usd": 0.0005,
        "task_low": 0.0003,
        "task_value": 140000.0,
    }
    task = {**_result()["profiles"][0]["tier2"][0], "openrouter_id": "acme/e", "task_value": 1400.0}
    result = {
        "profiles": [
            {
                "profile": "routine",
                "tier2": [
                    {**cheap_call, "task_value": 200000.0, "openrouter_id": "lead"},
                    cheap_call,
                ],
            },
            {"profile": "engineering", "tier2": [task]},
        ]
    }
    pick = trial.candidate(result, ctx.config, {"lead"})
    assert pick["openrouter_id"] == "acme/e"  # not the per-call one, by orders of magnitude


def _result(**pick):
    base = {
        "aa_id": "acme/new",
        "name": "New",
        "openrouter_id": "acme/new",
        "effort": "",
        "score": 70.0,
        "task_usd": 0.05,
        "task_low": 0.03,
        "task_high": 0.07,
        "task_weight": 0.0,
    }
    # "fresh": the trial's review takes it as today's numbers instead of reading the factories
    return {
        "fresh": True,
        "profiles": [{"profile": "engineering", "tier2": [{**base, **pick}], "tier1": []}],
    }


def test_the_trial_slot_waits_for_the_founder_and_ends_with_a_report(factory, monkeypatch):  # noqa: F811
    ctx = make_ctx(factory)
    assert trial.candidate(_result(task_low=0.049), ctx.config, set()) is None  # narrow range
    assert trial.candidate(_result(task_weight=0.6), ctx.config, set()) is None  # measured
    flagged = {"worker": {"tasks": 67, "done_rate": 0.49, "flagged": True}}
    assert trial.candidate(_result(house=flagged), ctx.config, set()) is None  # worse here
    msg = trial.propose(ctx, _result())
    assert msg is not None and msg.kind.value == "decision" and ctx.config.models.trial is None
    assert trial.propose(ctx, _result()) is None  # one waits already
    assert trial.on_answer(ctx, msg, FounderAnswer(option_key="trial"))
    t = ctx.config.models.trial
    assert t.model == "acme/new" and t.cluster == "engineering" and t.started_at
    monkeypatch.setattr(ctx.store, "model_cost_since", lambda *a: 0.2)
    assert not trial.review(ctx, _result())  # budget left, still an estimate
    assert trial.review(ctx, _result(task_weight=0.7))  # measured: ends and reports
    assert ctx.config.models.trial is None


def test_not_now_rests_the_proposals_a_week_and_that_model_a_month(factory):  # noqa: F811
    """Founder, 27/10: three proposals in one afternoon, each right after the last "Agora não",
    and "Agora não" meant never."""
    from datetime import UTC, datetime, timedelta

    ctx = make_ctx(factory)
    msg = trial.propose(ctx, _result())
    trial.on_answer(ctx, msg, FounderAnswer(option_key="later"))
    assert list(json.loads(ctx.store.get(trial.DECLINED))) == ["acme/new"]
    ctx.store.withdraw_message(msg.id)
    assert trial.propose(ctx, _result()) is None  # no new proposal the same week
    ago = lambda d: (datetime.now(UTC) - timedelta(days=d)).isoformat()  # noqa: E731
    ctx.store.set(trial.ANSWERED_AT, ago(8))
    assert trial.propose(ctx, _result()) is None  # a week later, but that model rests a month
    ctx.store.set(trial.DECLINED, json.dumps({"acme/new": ago(31)}))
    assert trial.propose(ctx, _result()) is not None  # not now was not never


def test_the_router_gives_the_trial_one_story_in_n_and_never_a_complex_one(factory):  # noqa: F811
    ctx = make_ctx(factory)
    router = ctx.router
    router.config.models.trial = TrialSlot(
        cluster="engineering", model="acme/new", every=2, budget_usd=1.0, started_at="x"
    )
    picked = [
        s for s in (f"S-{i}" for i in range(40)) if router.trial_for("worker", "tier2", "", s)
    ]
    assert 5 < len(picked) < 35  # about one in two, the same story always the same way
    assert router.trial_for("worker", "tier2", "", picked[0]).model == "acme/new"
    assert router.trial_for("worker", "tier2", "COMPLEX", picked[0]) is None
    assert router.trial_for("worker", "tier1", "", picked[0]) is None
    assert router.trial_for("architect", "tier2", "", picked[0]) is None  # another cluster
    router._trial_spent, router._trial_checked_at = 5.0, 10**12  # the budget is spent
    assert router.trial_for("worker", "tier2", "", picked[0]) is None


def test_the_founder_starts_tunes_and_ends_the_trial_from_the_screen(factory, monkeypatch):  # noqa: F811
    ctx = make_ctx(factory)
    monkeypatch.setattr(
        trial, "status", lambda c: {"running": False, "candidate": {
            "cluster": "engineering", "openrouter_id": "acme/new", "name": "New", "effort": "high",
        }} if c.config.models.trial is None else {"running": True}
    )
    trial.configure(ctx, start=True)
    assert ctx.config.models.trial.model == "acme/new" and ctx.config.models.trial.every == 10
    trial.configure(ctx, every=5, budget_usd=2.5)
    assert ctx.config.models.trial.every == 5 and ctx.config.models.trial.budget_usd == 2.5
    import pytest

    with pytest.raises(ValueError):
        trial.configure(ctx, every=1)
    trial.stop(ctx)
    assert ctx.config.models.trial is None


def test_a_house_record_reaches_the_benchmark_by_a_dated_id_and_in_every_role():
    """Founder, 27/10: deepseek-v4-flash-0731 (37 Worker tasks) showed nothing, the benchmark
    lists that model undated; and MiMo Flash's Worker record showed "—" in the strategy table."""
    from loompa.llm.aa_rank import house_aa_id

    known = {"deepseek/deepseek-v4-flash", "deepseek/deepseek-v4-flash-0420"}
    assert house_aa_id("deepseek/deepseek-v4-flash-0420", known) == ("deepseek/deepseek-v4-flash-0420", False)
    assert house_aa_id("deepseek/deepseek-v4-flash-0731", known) == ("deepseek/deepseek-v4-flash", True)
    assert house_aa_id("deepseek/deepseek-v4-pro-0731", known) == (None, False)
