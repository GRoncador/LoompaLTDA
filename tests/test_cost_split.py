"""ADR-0088: every model call's cost on the story, by how it was paid. A call through an API costs
dollars; a call a flat monthly plan served costs a share of the plan's monthly quota and, at that
share, of its price. The card, the sprint report, `loompa costs` and the Costs panel keep the two
apart. No network."""

from __future__ import annotations

from loompa import sprint_report
from loompa.agents import MasterAgent, ProductOwnerAgent
from loompa.comms import audit_executive_text
from loompa.config import default_config
from loompa.finance import CostTracker, UsageRecord
from loompa.finance import split as cost_split
from loompa.finance.cost_report import cost_report
from loompa.store import Store
from test_dashboard import client  # noqa: F401
from test_engine import factory  # noqa: F401

BASE = "/api/factories/demo-hq"


def _plan_call(story: str | None, allowance: float, *, charged: float = 0.0) -> UsageRecord:
    return UsageRecord(
        agent="Worker Loompa",
        role="worker",
        provider="opencode_go",
        model="mimo-v2.6-pro",
        tier="tier2",
        input_tokens=1000,
        output_tokens=100,
        story_id=story,
        reported_cost=charged,
        allowance_usd=allowance,
        list_cost_usd=0.4,
    )


def _api_call(story: str | None, cost: float) -> UsageRecord:
    return UsageRecord(
        agent="Worker Loompa",
        role="worker",
        provider="openrouter",
        model="m",
        tier="tier2",
        input_tokens=1000,
        output_tokens=100,
        story_id=story,
        reported_cost=cost,
    )


def _tracker() -> tuple[Store, CostTracker]:
    store = Store(":memory:")
    store.upsert_story({"id": "S-1", "factory": "f", "title": "Login", "stage": "DEV"})
    return store, CostTracker(store, default_config(), "f")


def test_a_plan_call_records_its_plan_pool_and_price():
    store, t = _tracker()
    rec = _plan_call("S-1", 1.5)
    t.record(rec)
    assert (rec.plan, rec.plan_label, rec.plan_pool_usd, rec.plan_price_usd) == (
        "opencode_go:go",
        "OpenCode Go",
        60,
        10,
    )
    row = store.usage_window("f", "", "9999")[0]
    assert row["plan"] == "opencode_go:go" and row["plan_pool_usd"] == 60


def test_a_story_keeps_api_and_plan_apart():
    store, t = _tracker()
    t.record(_api_call("S-1", 0.1))
    t.record(_plan_call("S-1", 1.5))
    t.record(_plan_call("S-1", 1.5, charged=0.02))  # past the quota: Extra Usage charged it
    t.record(_api_call(None, 9.0))  # outside the story: not on its card
    s = cost_split.by_story(store, "f")["S-1"]
    assert s["api_usd"] == 0.1 and s["api_calls"] == 1 and s["paid_usd"] == 0.12
    (go,) = s["plans"]
    assert go["label"] == "OpenCode Go" and go["calls"] == 2
    assert go["quota_fraction"] == 0.05  # 3 of the US$ 60 pool
    assert go["plan_cost_usd"] == 0.5  # 5% of US$ 10
    assert go["list_cost_usd"] == 0.8 and go["extra_usd"] == 0.02
    assert s["list_cost_usd"] == 0.9  # the whole story through an API
    # the card's dollars stay what was paid
    assert store.get_story("S-1")["cost_usd"] == 0.12


def test_the_share_of_the_month_stays_what_it_was_when_the_plan_changes():
    store, t = _tracker()
    t.record(_plan_call("S-1", 6.0))  # 10% of a US$ 60 pool
    cfg = default_config()
    cfg.providers["opencode_go"].plans["go"].allowance_usd = 120
    cfg.providers["opencode_go"].plans["go"].price_usd = 20
    CostTracker(store, cfg, "f").record(_plan_call("S-1", 6.0))  # 5% of the new pool
    (go,) = cost_split.by_story(store, "f", cfg)["S-1"]["plans"]
    assert go["quota_fraction"] == 0.15
    assert go["plan_cost_usd"] == 2.0  # US$ 1 of the old price + US$ 1 of the new


def test_plan_calls_from_before_get_the_plan_their_provider_is_on():
    store = Store(":memory:")
    store.record_usage(
        factory="f",
        story_id="S-1",
        agent="w",
        role="worker",
        provider="opencode_go",
        model="mimo-v2.6-pro",
        tier="tier2",
        cost_usd=0.0,
        cost_source="subscription",
        allowance_usd=3.0,
        plan_cost_usd=2.0,  # over the model's own limit, as before 08/11: four times too high
        list_cost_usd=0.2,
    )
    CostTracker(store, default_config(), "f")  # opening the factory fills them once
    row = store.usage_window("f", "", "9999")[0]
    assert (row["plan"], row["plan_pool_usd"], row["plan_price_usd"]) == ("opencode_go:go", 60, 10)
    (go,) = cost_split.by_story(store, "f")["S-1"]["plans"]
    assert go["quota_fraction"] == 0.05 and go["plan_cost_usd"] == 0.5


def test_a_sprint_adds_its_stories_quota_shares_and_says_both_to_the_founder():
    a = cost_split.split(
        [
            {"cost_usd": 0.3},
            {
                "cost_source": "subscription",
                "provider": "opencode_go",
                "plan": "opencode_go:go",
                "plan_label": "OpenCode Go",
                "plan_pool_usd": 60,
                "plan_price_usd": 10,
                "allowance_usd": 1.2,
                "list_cost_usd": 0.7,
            },
        ]
    )
    total = cost_split.merge([a, a])
    assert total["api_usd"] == 0.6 and total["api_calls"] == 2
    (go,) = total["plans"]
    assert go["quota_fraction"] == 0.04 and go["calls"] == 2 and go["list_cost_usd"] == 1.4
    rows = sprint_report._split_rows(total)
    text = "\n".join(f"{k} {v}{d}" for k, v, d in rows)
    assert "via API (pago por chamada) US$ 0.6000" in text
    assert "plano OpenCode Go 4,0% da cota do mês ≈ US$ 0.4000 dos US$ 10/mês" in text
    assert not audit_executive_text(text) and not audit_executive_text(cost_split.founder_text(a))
    assert sprint_report._plan_cell(a) == " + 2,0% OpenCode Go"
    assert "2.00% of the OpenCode Go monthly quota" in sprint_report._plan_english(a)
    assert cost_split.pct(0.0004) == "<0,1%" and cost_split.pct(0) == "0,0%"


def test_without_a_plan_the_split_is_only_the_api():
    s = cost_split.split([{"cost_usd": 0.25}, {"cost_usd": 0.05}])
    assert s == {
        "api_usd": 0.3,
        "api_calls": 2,
        "paid_usd": 0.3,
        "plan_cost_usd": 0.0,
        "list_cost_usd": 0.3,
        "plans": [],
    }
    assert sprint_report._split_rows(s) == [] and sprint_report._plan_cell(s) == ""


def test_loompa_costs_splits_each_story():
    store, t = _tracker()
    t.record(_api_call("S-1", 0.1))
    t.record(_plan_call("S-1", 3.0))
    r = cost_report(store, "f")
    (story,) = r["by_story"]
    assert story["cost_split"]["plans"][0]["quota_fraction"] == 0.05
    assert r["split"]["api_usd"] == 0.1


def test_the_card_the_drawer_and_the_costs_panel_carry_the_split(client):  # noqa: F811
    ctx = client.app.state.hub.get("demo-hq").ctx
    sid = ProductOwnerAgent(ctx).add_item("Login").story_id
    ctx.tracker.record(_api_call(sid, 0.1))
    ctx.tracker.record(_plan_call(sid, 3.0))
    cards = [c for col in client.get(f"{BASE}/overview").json()["columns"] for c in col["stories"]]
    card = next(c for c in cards if c["id"] == sid)
    assert card["cost_split"]["api_usd"] == 0.1
    assert card["cost_split"]["plans"][0]["quota_fraction"] == 0.05
    drawer = client.get(f"{BASE}/stories/{sid}").json()["story"]
    assert drawer["cost_split"]["plans"][0]["label"] == "OpenCode Go"
    panel = client.get(f"{BASE}/finance").json()["split"]
    assert panel["api_usd"] >= 0.1 and panel["plans"][0]["calls"] == 1


async def test_the_sprint_report_shows_the_plan_line(client):  # noqa: F811
    ctx = client.app.state.hub.get("demo-hq").ctx
    po = ProductOwnerAgent(ctx)
    sid = po.add_item("Login").story_id
    sprint = MasterAgent(ctx).start_sprint([sid], goal="Entrar")
    ctx.tracker.record(_api_call(sid, 0.1))
    ctx.tracker.record(_plan_call(sid, 3.0))
    report = sprint_report.measure(ctx.store, ctx.slug, sprint)
    assert report["totals"]["cost_split"]["plans"][0]["quota_fraction"] == 0.05
    md = sprint_report.render_markdown(report)
    assert "plano OpenCode Go | 5,0% da cota do mês" in md
    assert "+ 5,0% OpenCode Go" in md


async def test_the_cap_counts_each_plan_calls_share_of_the_plan_price(factory):  # noqa: F811
    """Founder, 12/11: a story run on OpenCode Go paid US$ 0 per call and never paused."""
    from loompa.engine import load_state
    from loompa.finance.story_cap import cap_amounts, cap_spent, over_cap, predict, story_spent
    from test_engine import make_ctx, seed_story

    ctx = make_ctx(factory)
    ctx.config.budget.story_cap_usd = 1.0
    sid = seed_story(ctx, "Sprites")
    ctx.tracker.record(_api_call(sid, 0.2))
    ctx.tracker.record(_plan_call(sid, 3.0))  # 5% of the US$ 60 pool = US$ 0.50 of US$ 10
    assert round(story_spent(ctx, sid), 4) == 0.7
    assert ctx.store.get_story(sid)["cost_usd"] == 0.2  # the card's dollars stay what was paid
    state = load_state(ctx, sid)
    assert over_cap(ctx, state) is None
    ctx.tracker.record(_plan_call(sid, 3.0))
    assert round(over_cap(ctx, state), 4) == 1.2  # past US$ 1 only with the plan's share
    assert round(cap_spent(ctx, sid), 4) == 1.2 and cap_amounts(ctx.store, ctx.slug)[sid] == 1.2
    # the forecast reads deliveries made on the plan, which cost US$ 0 per call
    done = [
        {"id": f"D-{i}", "state": {"kind": "feature", "complexity": "SIMPLE"}} for i in range(10)
    ]
    f = predict(done, "feature", "SIMPLE", 9.0, spent={d["id"]: 0.5 for d in done})
    assert (f.limit, f.stories) == (0.5, 10)
    await ctx.aclose()


def test_the_card_compares_its_limit_with_the_plan_share(client):  # noqa: F811
    ctx = client.app.state.hub.get("demo-hq").ctx
    sid = ProductOwnerAgent(ctx).add_item("Login").story_id
    ctx.tracker.record(_plan_call(sid, 3.0))
    cards = [c for col in client.get(f"{BASE}/overview").json()["columns"] for c in col["stories"]]
    card = next(c for c in cards if c["id"] == sid)
    assert card["cost_usd"] == 0 and card["cost_counted_usd"] == 0.5
    assert client.get(f"{BASE}/stories/{sid}").json()["story"]["cost_counted_usd"] == 0.5
