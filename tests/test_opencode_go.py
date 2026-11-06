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


def test_a_plan_call_costs_nothing_against_the_cap_and_keeps_the_list_price():
    cfg = default_config()
    cfg.budget.cap_usd = 1.0
    store = Store(":memory:")
    t = CostTracker(store, cfg, "f")
    rec = UsageRecord(
        agent="worker",
        role="worker",
        provider="opencode_go",
        model="mimo-v2.6-pro",
        tier="tier2",
        input_tokens=1_000_000,
        output_tokens=1_000_000,
        reported_cost=0.5,
    )
    assert t.record(rec) == 0.0
    listed = t.cost_of("xiaomi/mimo-v2.6-pro", 1_000_000, 1_000_000)
    assert listed > 0 and rec.list_cost_usd == listed
    assert t.status().period_cost_usd == 0.0
    plan = cost_report(store, "f")["subscription"]
    assert plan == {"calls": 1, "list_cost_usd": listed}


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
