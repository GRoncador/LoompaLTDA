"""Plan 25.8: OpenCode Go, a flat monthly plan served through an API key."""

import httpx
import respx

from loompa import __version__
from loompa.config import default_config
from loompa.config.schema import ModelCandidate
from loompa.finance import CostTracker, UsageRecord
from loompa.finance.cost_report import cost_report
from loompa.llm import ModelRouter
from loompa.llm.providers import Message, OpenAICompatibleProvider, llm_session
from loompa.store import Store

URL = "https://opencode.ai/inference/go/openai/v1/chat/completions"
OK = {
    "model": "mimo-v2.6-pro",
    "choices": [{"finish_reason": "stop", "message": {"content": "ok"}}],
    "usage": {"prompt_tokens": 10, "completion_tokens": 2},
}


@respx.mock
async def test_every_call_carries_a_session_and_our_own_user_agent():
    """Go refuses a call without `x-opencode-session` (400 MissingSessionID) and generic HTTP
    user agents: a session's calls share its id, a loose call gets one of its own."""
    cfg = default_config()
    route = respx.post(URL).mock(return_value=httpx.Response(200, json=OK))
    go = OpenAICompatibleProvider(
        "opencode_go", cfg.providers["opencode_go"], secrets={"OPENCODE_GO_API_KEY": "sk-go"}
    )
    with llm_session("S-001:worker"):
        await go.complete("mimo-v2.6-pro", [Message("user", "u")])
    await go.complete("mimo-v2.6-pro", [Message("user", "u")])
    first, loose = (c.request.headers for c in route.calls)
    assert first["x-opencode-session"] == "S-001:worker"
    assert loose["x-opencode-session"].startswith("ses_")
    assert first["user-agent"] == f"loompa/{__version__}"
    assert first["authorization"] == "Bearer sk-go"
    assert "x-session-id" not in first


def test_the_plan_goes_before_the_makers_own_keys_and_openrouter_stays_the_reserve():
    cfg = default_config()
    tier = [ModelCandidate(provider="openrouter", model="xiaomi/mimo-v2.6-pro")]
    router = ModelRouter(
        cfg, providers={}, secrets={"XIAOMI_API_KEY": "sk-x", "OPENCODE_GO_API_KEY": "sk-go"}
    )
    assert [(c.provider, c.model) for c in router.direct_first(tier)] == [
        ("opencode_go", "mimo-v2.6-pro"),
        ("xiaomi", "mimo-v2.6-pro"),
        ("openrouter", "xiaomi/mimo-v2.6-pro"),
    ]
    no_key = ModelRouter(cfg, providers={}, secrets={})
    assert [c.provider for c in no_key.direct_first(tier)] == ["openrouter"]


def test_a_plan_call_counts_what_the_answer_charged_and_keeps_the_list_price():
    """Inside the plan `usage.cost` is 0; with Extra Usage on, the balance pays and that counts
    against the cap. The list price comes from `opencode.list_cost`, else from the table."""
    cfg = default_config()
    cfg.budget.cap_usd = 1.0
    store = Store(":memory:")
    t = CostTracker(store, cfg, "f")

    def rec(**kw) -> UsageRecord:
        return UsageRecord(
            agent="worker",
            role="worker",
            provider="opencode_go",
            model="mimo-v2.6-pro",
            tier="tier2",
            input_tokens=1_000_000,
            output_tokens=1_000_000,
            **kw,
        )

    inside = rec(reported_cost=0.0)
    assert t.record(inside) == 0.0
    listed = t.cost_of("xiaomi/mimo-v2.6-pro", 1_000_000, 1_000_000)
    assert listed > 0 and inside.list_cost_usd == listed
    assert t.status().period_cost_usd == 0.0
    extra = rec(reported_cost=0.25, list_cost_usd=0.4)
    assert t.record(extra) == 0.25 and extra.list_cost_usd == 0.4
    assert t.status().period_cost_usd == 0.25
    plan = cost_report(store, "f")["subscription"]
    assert plan["calls"] == 2 and plan["list_cost_usd"] == round(listed + 0.4, 6)


def test_the_answer_gives_the_list_price_and_free_models_are_never_routed():
    from loompa.llm.modelsdev import byok_table
    from loompa.llm.providers import _parse_openai_response

    data = {**OK, "usage": {**OK["usage"], "cost": 0, "opencode": {"list_cost": 0.012}}}
    resp = _parse_openai_response(data, "mimo-v2.6-pro", "opencode_go", 1)
    assert resp.cost_usd == 0.0 and resp.list_cost_usd == 0.012
    cfg = default_config()
    cfg.providers["opencode_go"].byok_models["reflection/beam"] = "beam-free"
    assert "reflection/beam" not in byok_table(cfg, "opencode_go")


def test_an_effort_the_model_card_does_not_list_stays_off_the_plan(monkeypatch):
    """models.dev lists low/high/max for Go's DeepSeek V4.1 Flash: medium goes to OpenRouter."""
    from loompa.llm import router as router_mod
    from loompa.llm.modelsdev import ModelCard

    def fake(config, provider, model, data=None):
        if provider == "opencode_go":
            return ModelCard(provider="opencode-go", id=model, efforts=("low", "high", "max"))
        return None

    monkeypatch.setattr(router_mod, "modelsdev_card", fake)
    cfg = default_config()
    tier = [ModelCandidate(provider="openrouter", model="deepseek/deepseek-v4.1-flash")]
    r = ModelRouter(cfg, providers={}, secrets={"OPENCODE_GO_API_KEY": "k"})
    assert [c.provider for c in r.direct_first(tier, "high")] == ["opencode_go", "openrouter"]
    assert [c.provider for c in r.direct_first(tier, "medium")] == ["openrouter"]


def test_go_plus_is_the_same_provider_with_another_plan_name():
    cfg = default_config()
    cfg.providers["opencode_go"].subscription = "go_plus"
    store = Store(":memory:")
    t = CostTracker(store, cfg, "f")
    rec = UsageRecord(
        agent="w",
        role="worker",
        provider="opencode_go",
        model="glm-5.3",
        tier="tier2",
        input_tokens=10,
        output_tokens=10,
    )
    assert t.record(rec) == 0.0 and rec.cost_source == "subscription"


def test_the_benchmark_offers_one_button_per_provider_that_serves_the_model():
    """Plan 25.8, revised 06/11: only the providers with a key, in the settings screen's order
    (OpenCode Go, OpenRouter, then the makers). A model only OpenRouter serves gets its button."""
    from loompa.llm.aa_rank import provider_routes

    cfg = default_config()
    of = provider_routes(
        cfg, {"OPENROUTER_API_KEY": "k", "OPENCODE_GO_API_KEY": "g", "XIAOMI_API_KEY": "x"}
    )
    got = [(r["provider"], r["model"]) for r in of("xiaomi/mimo-v2.6-pro")]
    assert got == [
        ("opencode_go", "mimo-v2.6-pro"),
        ("openrouter", "xiaomi/mimo-v2.6-pro"),
        ("xiaomi", "mimo-v2.6-pro"),
    ]
    no_maker_key = provider_routes(cfg, {"OPENROUTER_API_KEY": "k"})
    assert [r["provider"] for r in no_maker_key("xiaomi/mimo-v2.6-pro")] == ["openrouter"]
    assert [r["provider"] for r in of("someone/only-on-openrouter")] == ["openrouter"]
    assert of(None) == []


def test_the_routes_go_cheapest_first_with_each_ones_cost_and_share_of_the_plan(monkeypatch):
    """Founder, 10/11: a plan route costs its list price times the plan's price over the model's
    monthly limit (Go: US$ 10 for US$ 60 of MiMo Flash); every other route is compared against
    the plan's US$ 10, or against the month's budget when the factory has no plan."""
    from loompa.config.schema import Price
    from loompa.llm import aa_rank, modelsdev

    prices = {
        ("openrouter", "xiaomi/mimo-v2.6-flash"): Price(input=0.2, output=0.4, cached_input=0.02),
        ("opencode_go", "mimo-v2.6-flash"): Price(input=0.14, output=0.28, cached_input=0.0028),
        ("xiaomi", "mimo-v2.6-flash"): Price(input=0.14, output=0.28, cached_input=0.0028),
    }
    monkeypatch.setattr(modelsdev, "price", lambda cfg, p, m: prices.get((p, m)))
    cfg = default_config()
    keys = {"OPENROUTER_API_KEY": "k", "OPENCODE_GO_API_KEY": "g", "XIAOMI_API_KEY": "x"}
    routes = aa_rank.provider_routes(cfg, keys, shares=(0.5, 0.0, 0.5))("xiaomi/mimo-v2.6-flash")
    assert [r["provider"] for r in routes] == ["opencode_go", "xiaomi", "openrouter"]
    basis = aa_rank.cost_basis(cfg, keys)
    assert basis["kind"] == "plan" and basis["usd"] == 10.0
    aa_rank.price_routes(routes, 0.30, basis)  # US$ 0.30 a task at OpenRouter's price
    go, xiaomi, router = routes
    assert router["task_usd"] == 0.3 and router["share"] == 0.03  # 3% of US$ 10
    assert xiaomi["task_usd"] == 0.21  # list price 0.21 against OpenRouter's 0.30
    limit = cfg.providers["opencode_go"].plans["go"].limits_usd["mimo-v2.6-flash"]
    assert go["plan"]["limit_usd"] == limit
    assert go["share"] == round(0.21 / limit, 6)  # of the model's monthly limit
    assert go["task_usd"] == round(0.21 * 10 / limit, 6)
    # no plan with a key: the month's budget is the basis
    no_plan = aa_rank.cost_basis(cfg, {"OPENROUTER_API_KEY": "k"})
    assert no_plan["kind"] == "budget" and no_plan["usd"] > 0


def test_a_plan_call_keeps_its_allowance_and_its_share_of_the_plan_price():
    """Plan 25.8c: `opencode.allowance` is what the call took from the model's monthly limit
    (the list price when the answer has none); its share of the price is the plan's cost."""
    from loompa.llm.providers import _parse_openai_response

    data = {**OK, "usage": {**OK["usage"], "cost": 0, "opencode": {"allowance": 1.5}}}
    assert _parse_openai_response(data, "m", "opencode_go", 1).allowance_usd == 1.5
    nested = {**OK, "opencode": {"allowance": {"used": 0.2}}}
    assert _parse_openai_response(nested, "m", "opencode_go", 1).allowance_usd == 0.2

    cfg = default_config()  # Go: US$ 10 for a US$ 60 pool every model's allowance counts in
    store = Store(":memory:")
    t = CostTracker(store, cfg, "f")
    rec = UsageRecord(
        agent="w",
        role="worker",
        provider="opencode_go",
        model="mimo-v2.6-pro",
        tier="tier2",
        input_tokens=1,
        output_tokens=1,
        reported_cost=0.0,
        allowance_usd=1.5,
    )
    assert t.record(rec) == 0.0
    assert rec.plan_cost_usd == 0.25  # 2.5% of the pool = 2.5% of US$ 10
    unreported = UsageRecord(
        agent="w",
        role="worker",
        provider="opencode_go",
        model="mimo-v2.6-pro",
        tier="tier2",
        input_tokens=0,
        output_tokens=0,
        reported_cost=0.0,
        list_cost_usd=0.3,
    )
    t.record(unreported)
    assert unreported.allowance_usd == 0.3


def test_the_windows_add_every_model_in_one_pool():
    """Tamagotchi 06-08/11: the answers' allowance is list price x 60 / the model's limit, one
    pool for every model (their sum, 34% of US$ 60, matched the Console's 31%). Divided by MiMo
    Pro's own US$ 15 limit, the panel showed 73% of the month for 19%."""
    from datetime import UTC, datetime, timedelta

    from loompa.finance.plans import plan_usage, pool_of

    now = datetime(2026, 11, 8, 12, tzinfo=UTC)

    def row(hours_ago: float, model: str, allowance: float, listed: float) -> dict:
        return {
            "provider": "opencode_go",
            "model": model,
            "cost_source": "subscription",
            "created_at": (now - timedelta(hours=hours_ago)).isoformat(),
            "allowance_usd": allowance,
            "list_cost_usd": listed,
        }

    rows = [
        row(1, "mimo-v2.6-pro", 4.0, 1.0),  # Pro counts 4x its list price
        row(2, "mimo-v2.6-flash", 2.0, 2.0),
        row(30, "mimo-v2.6-flash", 6.0, 6.0),
        row(60, "mimo-v2.6-pro", 8.0, 2.0),
    ]
    cfg = default_config()
    (go,) = plan_usage(cfg, rows_of=lambda *_: rows, now=now)
    w = {x.key: x for x in go.windows}
    assert (w["5h"].used_usd, w["5h"].limit_usd, w["5h"].model) == (6.0, 12.0, "mimo-v2.6-pro")
    assert (w["1w"].used_usd, w["1w"].limit_usd) == (20.0, 30.0)
    assert w["1m"].fraction == round(20 / 60, 4)
    # rolling windows: the 5h one starts to free when its oldest call leaves, empties with the newest
    assert w["5h"].frees_at == (now + timedelta(hours=3)).isoformat()
    assert w["5h"].clears_at == (now + timedelta(hours=4)).isoformat()
    assert go.month_cost_usd == round(10 * 20 / 60, 4)
    # a plan with no pool set reads it from the calls that reported their own allowance
    plan = cfg.providers["opencode_go"].plans["go"].model_copy(update={"allowance_usd": 0.0})
    assert pool_of(plan, rows) == 60.0
    assert pool_of(plan, []) == 60.0  # most models' limit


def test_without_a_plan_nothing_shows():
    from loompa.finance.plans import plan_usage

    cfg = default_config()
    cfg.providers["opencode_go"].subscription = ""
    assert plan_usage(cfg, rows_of=lambda *_: []) == []


async def test_a_model_the_account_region_refuses_is_named_in_the_key_test():
    """OpenCode, 06/11: a key works, but the account allows only US/EU-hosted models."""
    from loompa.llm.probe import probe_provider

    cfg = default_config()
    with respx.mock:
        respx.post(URL).respond(
            400,
            json={
                "error": {
                    "type": "invalid_request_error",
                    "message": "This Go model is hosted outside Europe and the United States. "
                    "Select Global at https://opencode.ai/console/org_x/settings/privacy#regions",
                }
            },
        )
        got = await probe_provider(
            cfg, "opencode_go", secrets={"OPENCODE_GO_API_KEY": "k"}, model="deepseek-v4.1-flash"
        )
    assert not got.ok and "Global" in got.detail and "chave válida" in got.detail
