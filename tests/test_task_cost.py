"""ADR-0066: the ranking orders by US$ per task, and a cheap probe measures verbosity."""

from __future__ import annotations

import asyncio
import json

from loompa.finance.house import HouseScore
from loompa.llm import task_cost, verbosity
from loompa.llm.aa_rank import hold, parse, rank
from loompa.llm.providers import LLMResponse, MockProvider
from test_aa_rank import RAW
from test_engine import factory, make_ctx  # noqa: F401, F811


def worker(model: str, cost: float, tokens: int, done: float) -> HouseScore:
    return HouseScore(role="worker", model=model, cost_usd=cost, tokens=tokens, done=done)


def test_a_model_that_writes_more_costs_more_per_task_than_its_price_says():
    st = task_cost.stats([worker("acme/a", 3.0, 30_000_000, 30), worker("acme/b", 1.0, 0, 0)])
    assert st.tokens["engineering"] == 1_000_000 and st.source["engineering"] == "hub"
    assert st.source["strategy"] == "default"  # too few of its own: the measured default
    real = st.real["engineering"]["acme/a"]
    measured = task_cost.per_unit("engineering", 0.05, st, real=real)
    assert measured.basis == "real" and measured.usd == 0.1  # US$ 3 over 30 delivered tasks
    # two models at nearly the same price per million: the verbose one costs more per task
    terse = task_cost.per_unit("engineering", 0.20, st, probe={"tokens": 1000}, ref=1000)
    wordy = task_cost.per_unit("engineering", 0.18, st, probe={"tokens": 2000}, ref=1000)
    assert terse.basis == wordy.basis == "probed" and wordy.usd > terse.usd
    rough = task_cost.per_unit("engineering", 0.18, st)
    assert rough.basis == "rough" and rough.usd == 0.18  # the natural conversion, 1M per task
    assert task_cost.ceiling_per_unit(1.25, "engineering", st) == 1.25


def test_tier_two_takes_only_measured_costs_and_tier_one_holds_the_converted_ceiling():
    entries = parse(RAW)
    cost = task_cost.TaskCost
    costs = {
        "acme/big-max": cost(1.0, "real", 40),
        "acme/mid": cost(0.2, "probed", verbosity=1.0),
        "acme/cheap": cost(0.1, "rough"),  # cheapest, but nobody measured it
        "acme/pricey": cost(9.0, "probed", verbosity=1.0),
    }
    r = rank(entries, "engineering", costs=costs, ceiling_unit=1.25, unit="tarefa")
    assert "acme/pricey" not in [p.aa_id for p in r.tier1]  # over the ceiling per task
    assert "acme/cheap" not in [p.aa_id for p in r.tier2]
    assert r.tier1[0].task_basis == "real" and r.tier1[0].task_usd == 1.0
    capped = {**costs, "acme/mid": cost(0.2, "probed", verbosity=1.0, capped=True)}
    r2 = rank(entries, "engineering", costs=capped, ceiling_unit=1.25, unit="tarefa")
    assert "acme/mid" not in [p.aa_id for p in r2.tier2]  # "at least" is not a measure


def test_tier_two_keeps_last_weeks_order_while_the_values_stay_inside_the_band():
    entries = {e.aa_id: e for e in parse(RAW)}
    a, b = (entries["acme/mid"], 10.0, 1.0, []), (entries["acme/cheap"], 10.0, 1.0, [])
    value = {"acme/mid": 100.0, "acme/cheap": 110.0}
    by = lambda x: value[x[0].aa_id]  # noqa: E731
    order = [b, a]  # by value, cheap first
    assert hold(order, by, ["acme/mid", "acme/cheap"], 0.2)[0] is a  # 10% better: holds
    value["acme/cheap"] = 130.0
    assert hold(order, by, ["acme/mid", "acme/cheap"], 0.2)[0] is b  # 30% better: moves up


def test_the_probe_fits_two_cents_and_never_measures_a_model_twice(tmp_path, monkeypatch):
    monkeypatch.setattr("loompa.llm.modelsdev.hub_cache_dir", lambda: tmp_path)
    limit, worst = verbosity.plan_cost(1.0, 5.0, free=False)
    assert worst <= verbosity.CAP_USD and limit < verbosity.MAX_OUT
    assert verbosity.plan_cost(10.0, 60.0, free=False)[0] == 0  # too expensive to probe
    assert verbosity.plan_cost(None, None, free=True) == (verbosity.MAX_OUT, 0.0)
    verbosity.save({"probes": {"acme/mid": {"tokens": 900}}, "spent": {}})
    entries = parse(RAW)
    for e in entries:
        e.price_in, e.price_out = 0.1, 0.4
    result = {
        "profiles": [
            {
                "tier1": [
                    {"aa_id": "acme/mid", "openrouter_id": "acme/mid"},
                    {"aa_id": "acme/big-max", "openrouter_id": "acme/big"},
                ],
                "tier2": [],
                "tier3": [],
            }
        ]
    }

    class Cfg:
        class models:  # noqa: N801
            tiers: dict = {}
            matrix: dict = {}
            vision: list = []

    items = verbosity.candidates(result, entries, Cfg)
    assert [i["aa_id"] for i in items] == ["acme/big-max"]  # the probed one is left alone
    assert items[0]["effort"] == "max" and 0 < items[0]["worst_usd"] <= verbosity.CAP_USD


def test_the_probe_records_output_tokens_and_a_cut_answer(tmp_path, monkeypatch, factory):  # noqa: F811
    monkeypatch.setattr("loompa.llm.modelsdev.hub_cache_dir", lambda: tmp_path)

    def script(model, messages, tools):
        cut = "bolts" in messages[-1].content
        return LLMResponse(
            content='{"ok": 1}', tool_calls=[], model=model, provider="openrouter",
            input_tokens=200, output_tokens=500 if cut else 300,
            finish_reason="length" if cut else "stop", cost_usd=0.001,
        )

    item = {
        "aa_id": "acme/x", "name": "X", "route": "acme/x", "effort": "", "max_tokens": 500,
        "worst_usd": 0.01, "too_expensive": False, "aliases": ["acme/x-xhigh"],
    }
    providers = {"openrouter": MockProvider("openrouter", script)}
    out = asyncio.run(verbosity.run(factory.config, {}, [item], providers=providers))
    assert out["measured"] == ["X"] and abs(out["spent"] - 0.003) < 1e-9
    saved = verbosity.probes()
    assert saved["acme/x"]["tokens"] == 1100 and saved["acme/x"]["capped"] is True
    assert saved["acme/x-xhigh"] == saved["acme/x"]  # one call, two AA names
    again = asyncio.run(verbosity.run(factory.config, {}, [item], providers=providers))
    assert again["measured"] == []  # never measured twice


def test_nothing_is_probed_before_the_founder_says_so(factory, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr("loompa.llm.modelsdev.hub_cache_dir", lambda: tmp_path)
    ctx = make_ctx(factory)
    item = {
        "aa_id": "acme/x", "name": "X", "route": "acme/x", "effort": "", "max_tokens": 500,
        "worst_usd": 0.01, "too_expensive": False, "aliases": [],
    }
    msg = verbosity.ask(ctx, [item])
    assert msg is not None and msg.kind.value == "decision"
    assert verbosity.ask(ctx, [item]) is None  # the same set already waits
    from loompa.comms import FounderAnswer

    assert verbosity.on_answer(ctx, msg, FounderAnswer(option_key="later")) is None
    assert json.loads(ctx.store.get(verbosity.DECLINED)) == ["acme/x"]
    ctx.store.withdraw_message(msg.id)
    assert verbosity.ask(ctx, [item]) is None  # declined: not asked again for the same models
    assert verbosity.probes() == {}
