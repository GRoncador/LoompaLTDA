import collections
import json
from typing import Any

import httpx
import pytest
import respx

from loompa.config import default_config
from loompa.config.schema import ModelCandidate
from loompa.finance import CostTracker
from loompa.llm import (
    LLMError,
    Message,
    MockProvider,
    ModelRouter,
    OpenAICompatibleProvider,
    QuotaExhausted,
    ToolCall,
    model_not_found,
)
from loompa.llm.providers import (
    AnthropicProvider,
    LLMResponse,
    _retry_after_seconds,
    extract_json,
    llm_session,
)
from loompa.store import Store

OPENAI_OK = {
    "id": "x",
    "model": "deepseek-chat",
    "choices": [
        {
            "finish_reason": "tool_calls",
            "message": {
                "content": "",
                "tool_calls": [
                    {
                        "id": "c1",
                        "type": "function",
                        "function": {"name": "read_file", "arguments": '{"path": "a.py"}'},
                    }
                ],
            },
        }
    ],
    "usage": {"prompt_tokens": 120, "completion_tokens": 20, "prompt_cache_hit_tokens": 100},
}


@respx.mock
async def test_openai_compatible_provider_parses_tool_calls(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "k")
    cfg = default_config()
    route = respx.post("https://api.deepseek.com/v1/chat/completions").mock(
        return_value=httpx.Response(200, json=OPENAI_OK)
    )
    p = OpenAICompatibleProvider("deepseek", cfg.providers["deepseek"])
    resp = await p.complete(
        "deepseek-chat",
        [Message("system", "s"), Message("user", "u")],
        tools=[{"name": "read_file", "parameters": {"type": "object"}}],
    )
    assert resp.tool_calls == [ToolCall("c1", "read_file", {"path": "a.py"})]
    assert (
        resp.input_tokens == 120
        and resp.cached_tokens == 100
        and resp.finish_reason == "tool_calls"
    )
    body = route.calls[0].request
    assert body.headers["Authorization"] == "Bearer k"
    assert b'"tools"' in body.content and b'"messages"' in body.content
    await p.aclose()


GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
SIGNED = {"google": {"thought_signature": "c2lnbmF0dXJl"}}
GEMINI_TOOL_CALL = {
    "id": "function-call-1",
    "type": "function",
    "extra_content": SIGNED,
    "function": {"name": "list_dir", "arguments": '{"path": "."}'},
}


def gemini_reply(tool_calls: list[dict] | None = None, text: str = "") -> httpx.Response:
    message: dict = {"content": text}
    if tool_calls:
        message["tool_calls"] = tool_calls
    return httpx.Response(
        200,
        json={
            "model": "gemini-3.5-flash-lite",
            "choices": [{"finish_reason": "stop", "message": message}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 2},
        },
    )


@respx.mock
async def test_a_session_keeps_openrouter_on_one_provider_and_stays_off_other_endpoints(
    monkeypatch,
):
    """OpenRouter routes every call with the same `x-session-id` to the provider that served the
    first, so its prompt cache holds the tool loop's history. Other endpoints never get it."""
    monkeypatch.setenv("OPENROUTER_API_KEY", "k")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "k")
    cfg = default_config()
    router = respx.post("https://openrouter.ai/api/v1/chat/completions").mock(
        return_value=httpx.Response(200, json=OPENAI_OK)
    )
    direct = respx.post("https://api.deepseek.com/v1/chat/completions").mock(
        return_value=httpx.Response(200, json=OPENAI_OK)
    )
    opr = OpenAICompatibleProvider("openrouter", cfg.providers["openrouter"])
    ds = OpenAICompatibleProvider("deepseek", cfg.providers["deepseek"])
    history = [Message("user", "u")]
    with llm_session("S-001:worker:abc"):
        await opr.complete("z-ai/glm-5.3-flash", history)
        await opr.complete("z-ai/glm-5.3-flash", history)
        await ds.complete("deepseek-chat", history)
    await opr.complete("z-ai/glm-5.3-flash", history)
    sent = [c.request.headers.get("x-session-id") for c in router.calls]
    assert sent == ["S-001:worker:abc", "S-001:worker:abc", None]
    assert "x-session-id" not in direct.calls[0].request.headers


def sent_tool_calls(route: respx.Route, call: int = -1) -> list[dict]:
    body = json.loads(route.calls[call].request.content)
    return [tc for m in body["messages"] for tc in m.get("tool_calls") or []]


@respx.mock
async def test_gemini_thought_signatures_go_back_with_the_function_call(monkeypatch):
    """Gemini 3 answers 400 ("missing a thought_signature") when a function call in the history
    does not carry the signature it came with. The adapter keeps it and returns it."""
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    p = OpenAICompatibleProvider("gemini", default_config().providers["gemini"])
    route = respx.post(GEMINI_URL).mock(
        side_effect=[gemini_reply([GEMINI_TOOL_CALL]), gemini_reply(text="pronto")]
    )
    tools = [{"name": "list_dir", "parameters": {"type": "object"}}]
    history = [Message("user", "olhe o projeto")]
    first = await p.complete("gemini-3.5-flash-lite", history, tools=tools)
    assert first.tool_calls == [ToolCall("function-call-1", "list_dir", {"path": "."})]
    assert first.tool_calls[0].extra == SIGNED
    assert "c2lnbmF0dXJl" not in repr(first.tool_calls[0])  # signatures stay out of logs
    history += [
        Message("assistant", "", tool_calls=first.tool_calls),
        Message("tool", "app/", tool_call_id="function-call-1"),
    ]
    await p.complete("gemini-3.5-flash-lite", history, tools=tools)
    (echoed,) = sent_tool_calls(route)
    assert echoed["extra_content"] == SIGNED and echoed["id"] == "function-call-1"
    assert route.call_count == 2  # no retry was needed


@respx.mock
async def test_signatures_are_never_sent_to_other_providers(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "k")
    p = OpenAICompatibleProvider("deepseek", default_config().providers["deepseek"])
    route = respx.post("https://api.deepseek.com/v1/chat/completions").mock(
        return_value=httpx.Response(
            200, json={"choices": [{"message": {"content": "ok"}}], "usage": {}}
        )
    )
    signed = ToolCall("c1", "list_dir", {}, extra=SIGNED)  # made by Gemini, replayed elsewhere
    await p.complete(
        "deepseek-chat",
        [Message("user", "u"), Message("assistant", "", tool_calls=[signed])],
    )
    (sent,) = sent_tool_calls(route)
    assert (
        "extra_content" not in sent and b"thought_signature" not in route.calls[0].request.content
    )


@respx.mock
async def test_gemini_history_from_another_model_is_retried_once_with_the_documented_bypass(
    monkeypatch,
):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    p = OpenAICompatibleProvider("gemini", default_config().providers["gemini"])
    refusal = httpx.Response(
        400,
        text='{"error": {"code": 400, "message": "Function call is missing a thought_signature '
        'in functionCall parts."}}',
    )
    route = respx.post(GEMINI_URL).mock(side_effect=[refusal, gemini_reply(text="ok")])
    foreign = ToolCall("c1", "list_dir", {})  # a call another provider made earlier in the loop
    resp = await p.complete(
        "gemini-3.5-flash-lite",
        [
            Message("user", "u"),
            Message("assistant", "", tool_calls=[foreign]),
            Message("tool", "app/", tool_call_id="c1"),
        ],
    )
    assert resp.text == "ok" and route.call_count == 2
    assert "extra_content" not in sent_tool_calls(route, 0)[0]
    assert sent_tool_calls(route, 1)[0]["extra_content"] == {
        "google": {"thought_signature": "skip_thought_signature_validator"}
    }
    assert foreign.extra is None  # the shared history is not rewritten


@respx.mock
async def test_only_that_exact_refusal_is_retried(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    p = OpenAICompatibleProvider("gemini", default_config().providers["gemini"])
    unsigned = [Message("assistant", "", tool_calls=[ToolCall("c1", "list_dir", {})])]
    route = respx.post(GEMINI_URL).mock(return_value=httpx.Response(400, text="bad request"))
    with pytest.raises(LLMError, match="bad request"):
        await p.complete("gemini-3.5-flash-lite", [Message("user", "u"), *unsigned])
    assert route.call_count == 1  # some other 400: not our business
    respx.reset()
    route = respx.post(GEMINI_URL).mock(
        return_value=httpx.Response(400, text="Function call is missing a thought_signature")
    )
    signed = [Message("assistant", "", tool_calls=[ToolCall("c1", "list_dir", {}, extra=SIGNED)])]
    with pytest.raises(LLMError, match="thought_signature"):
        await p.complete("gemini-3.5-flash-lite", [Message("user", "u"), *signed])
    assert route.call_count == 1  # everything was signed already: a retry cannot help


@respx.mock
async def test_an_unreadable_200_falls_through_instead_of_crashing_the_call(monkeypatch):
    """A 200 whose shape we cannot parse is provider trouble: it must reach the router as an
    LLMError (which falls through to the next candidate), never as a raw AttributeError."""
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    p = OpenAICompatibleProvider("gemini", default_config().providers["gemini"])
    respx.post(GEMINI_URL).mock(
        return_value=httpx.Response(
            200,
            json={  # tool_calls nested one level too deep: `tc` is a list, so `tc.get` blows up
                "choices": [{"message": {"content": "", "tool_calls": [[{"function": {}}]]}}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1},
            },
        )
    )
    with pytest.raises(LLMError, match="formato inesperado") as err:
        await p.complete("gemini-3.5-flash-lite", [Message("user", "u")])
    assert err.value.retryable and "tool_calls" in str(err.value)  # the body aids the diagnosis
    await p.aclose()


@respx.mock
async def test_a_gemini_rate_limit_becomes_quota_exhausted_not_a_crash(monkeypatch):
    """Google's OpenAI-compatible endpoint returns a 429 whose body is a *list*
    (`[{"error": {...}}]`), not the object every other server sends. Reading the retry delay
    happens while `QuotaExhausted` is being built, so a crash there replaced the quota error
    and escaped the router's fall-through — a rate limit killed the whole turn."""
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    p = OpenAICompatibleProvider("gemini", default_config().providers["gemini"])
    respx.post(GEMINI_URL).mock(
        return_value=httpx.Response(
            429,
            json=[
                {
                    "error": {
                        "code": 429,
                        "status": "RESOURCE_EXHAUSTED",
                        "message": "Quota exceeded for quota metric 'Generate requests'.",
                        "details": [
                            {
                                "@type": "type.googleapis.com/google.rpc.RetryInfo",
                                "retryDelay": "23s",
                            },
                        ],
                    }
                }
            ],
        )
    )
    with pytest.raises(QuotaExhausted) as err:
        await p.complete("gemini-3.5-flash-lite", [Message("user", "u")])
    assert err.value.status == 429 and err.value.retry_after == 23.0
    await p.aclose()


def test_retry_delay_survives_any_error_body():
    """`_retry_after_seconds` runs inside a `raise` expression: it must never raise itself."""

    def resp(body: Any) -> httpx.Response:
        return httpx.Response(429, json=body)

    assert _retry_after_seconds(resp([{"error": {"details": [{"retryDelay": "5s"}]}}])) == 5.0
    assert _retry_after_seconds(resp({"error": {"message": "try again in 300ms"}})) == 0.3
    for hostile in ([], ["nonsense"], [[{"error": {}}]], {"error": []}, "text", 7, None):
        assert _retry_after_seconds(resp(hostile)) is None
    assert _retry_after_seconds(httpx.Response(429, text="<html>502</html>")) is None
    assert _retry_after_seconds(httpx.Response(429, headers={"retry-after": "12"}, json=[])) == 12.0


@respx.mock
async def test_provider_errors(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "k")
    cfg = default_config()
    p = OpenAICompatibleProvider("deepseek", cfg.providers["deepseek"])
    respx.post("https://api.deepseek.com/v1/chat/completions").mock(
        return_value=httpx.Response(429, json={})
    )
    with pytest.raises(QuotaExhausted):
        await p.complete("deepseek-chat", [Message("user", "u")])
    respx.post("https://api.deepseek.com/v1/chat/completions").mock(
        return_value=httpx.Response(400, text="bad request")
    )
    with pytest.raises(LLMError, match="bad request"):
        await p.complete("deepseek-chat", [Message("user", "u")])
    monkeypatch.delenv("DEEPSEEK_API_KEY")
    p2 = OpenAICompatibleProvider("deepseek", cfg.providers["deepseek"])
    assert not p2.available()
    with pytest.raises(LLMError, match="DEEPSEEK_API_KEY"):
        await p2.complete("deepseek-chat", [Message("user", "u")])


@respx.mock
async def test_anthropic_provider(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    cfg = default_config()
    respx.post("https://api.anthropic.com/v1/messages").mock(
        return_value=httpx.Response(
            200,
            json={
                "model": "claude-sonnet-5",
                "stop_reason": "tool_use",
                "content": [
                    {"type": "text", "text": "hi"},
                    {"type": "tool_use", "id": "t1", "name": "done", "input": {"summary": "s"}},
                ],
                "usage": {"input_tokens": 10, "output_tokens": 5, "cache_read_input_tokens": 4},
            },
        )
    )
    p = AnthropicProvider("anthropic", cfg.providers["anthropic"])
    msgs = [
        Message("system", "sys"),
        Message("user", "u"),
        Message("assistant", "", tool_calls=[ToolCall("t0", "read_file", {"path": "a"})]),
        Message("tool", "content", tool_call_id="t0"),
    ]
    resp = await p.complete(
        "claude-sonnet-5", msgs, tools=[{"name": "done", "parameters": {"type": "object"}}]
    )
    assert (
        resp.text == "hi"
        and resp.tool_calls[0].name == "done"
        and resp.input_tokens == 14
        and resp.cached_tokens == 4
    )
    await p.aclose()


def scripted(model, messages, tools):
    return f"{model} says hi"


def two_provider_matrix():
    """A factory whose tiers name two providers, so a fall-through can be observed. Written here
    instead of leaning on the shipped defaults: what a new factory ships with is a product choice
    and must be free to change without breaking the router's tests."""
    from loompa.config.schema import ALL_CLUSTERS, ModelCandidate

    cfg = default_config()
    tiers = {
        "tier1": [ModelCandidate(provider="deepseek", model="deepseek-reasoner")],
        "tier2": [
            ModelCandidate(provider="gemini", model="gemini-3.5-flash-lite"),
            ModelCandidate(provider="deepseek", model="deepseek-chat"),
        ],
        "tier3": [ModelCandidate(provider="deepseek", model="deepseek-chat")],
    }
    cfg.models.tiers = {t: list(cs) for t, cs in tiers.items()}
    cfg.models.matrix = {c: {t: list(cs) for t, cs in tiers.items()} for c in ALL_CLUSTERS}
    return cfg


def single_provider_config():
    cfg = two_provider_matrix()
    cfg.models.tiers["tier2"] = [c for c in cfg.models.tiers["tier2"] if c.provider == "deepseek"][
        :1
    ]
    return cfg


async def test_router_falls_through_and_meters_cost():
    cfg = two_provider_matrix()
    store = Store(":memory:")
    tracker = CostTracker(store, cfg, "f")
    calls: list[str] = []
    bad = MockProvider("gemini", script=lambda m, msgs, t: QuotaExhausted("quota"))
    good = MockProvider("deepseek", script=scripted)
    router = ModelRouter(
        cfg,
        tracker=tracker,
        providers={"gemini": bad, "deepseek": good},
        on_call=lambda role, agent, rc: calls.append(rc.candidate.model),
    )
    rc = await router.complete(
        "worker", [Message("user", "hello world" * 100)], agent="worker-1", story_id="S-1"
    )
    assert (
        rc.candidate.provider == "deepseek"
        and rc.tier == "tier2"
        and rc.response.text == "deepseek-chat says hi"
    )
    assert calls == ["deepseek-chat"] and rc.cost_usd > 0
    assert (
        store.usage_totals("f")["calls"] == 1
        and store.usage_by("model", "f")[0]["key"] == "deepseek-chat"
    )
    # gemini flash-lite is now in cooldown: the second call skips it without invoking it again
    n = len(bad.calls)
    rc2 = await router.complete("architect", [Message("user", "x")], tier_override="tier2")
    assert rc2.candidate.provider == "deepseek" and len(bad.calls) == n
    # tier override to tier1 -> deepseek-reasoner heads that tier and answers
    rc3 = await router.complete("worker", [Message("user", "x")], tier_override="tier1")
    assert rc3.candidate.model == "deepseek-reasoner" and rc3.tier == "tier1"


async def test_the_router_knows_which_roles_are_in_a_call():
    """The office shows an agent at work while its model is called, a meeting's turn included."""
    cfg = single_provider_config()
    seen: list[dict[str, int]] = []

    def during(model, messages, tools):
        seen.append(dict(router.calling))
        return "ok"

    router = ModelRouter(cfg, providers={"deepseek": MockProvider("deepseek", script=during)})
    await router.complete("compliance", [Message("user", "x")])
    assert seen == [{"compliance": 1}] and not router.calling
    failing = ModelRouter(
        cfg,
        providers={"deepseek": MockProvider("deepseek", script=lambda *a: LLMError("boom"))},
        max_retries=0,
    )
    with pytest.raises(LLMError):
        await failing.complete("ux", [Message("user", "x")])
    assert not failing.calling


async def test_router_all_fail_raises():
    cfg = single_provider_config()
    router = ModelRouter(
        cfg,
        providers={"deepseek": MockProvider("deepseek", script=lambda *a: LLMError("boom"))},
        max_retries=0,
    )
    with pytest.raises(LLMError, match="todos os modelos"):
        await router.complete("worker", [Message("user", "x")])


async def test_router_waits_for_single_candidate_cooldown():
    cfg = single_provider_config()
    calls = {"n": 0}

    def flaky(model, messages, tools):
        calls["n"] += 1
        if calls["n"] == 1:
            return QuotaExhausted("cota", status=429, retry_after=0.05)
        return "back"

    router = ModelRouter(
        cfg, providers={"deepseek": MockProvider("deepseek", script=flaky)}, max_retries=0
    )
    rc = await router.complete("worker", [Message("user", "x")])
    assert rc.response.text == "back" and rc.attempts == 2 and calls["n"] == 2
    # a cooldown longer than the wait budget is reported instead of awaited
    calls["n"] = 0
    router._cooldown.clear()
    router.max_cooldown_wait = 0.01

    def slow(model, messages, tools):
        return QuotaExhausted("cota", status=429, retry_after=5)

    router._providers["deepseek"] = MockProvider("deepseek", script=slow)
    with pytest.raises(LLMError, match="excede o limite de espera"):
        await router.complete("worker", [Message("user", "x")])


def test_retry_after_is_parsed_from_header_and_gemini_body():
    from loompa.llm.providers import _retry_after_seconds

    assert _retry_after_seconds(httpx.Response(429, headers={"retry-after": "7"})) == 7.0
    body = {"error": {"message": "quota", "details": [{"retryDelay": "23s"}]}}
    assert _retry_after_seconds(httpx.Response(429, json=body)) == 23.0
    body = {"error": {"message": "Rate limit reached. Please try again in 1.5s."}}
    assert _retry_after_seconds(httpx.Response(429, json=body)) == 1.5
    assert _retry_after_seconds(httpx.Response(429, text="nope")) is None


def test_extract_json():
    assert extract_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json('prefix {"a": [1, 2]} suffix') == {"a": [1, 2]}
    assert extract_json("[1, 2]") == [1, 2]
    with pytest.raises(ValueError):
        extract_json("nothing here")


@respx.mock
async def test_reasoning_effort_reaches_the_payload(monkeypatch):
    """A reasoning model spends its output budget on thinking *and* answering. Sending the
    effort is how a short task keeps room for the answer."""
    monkeypatch.setenv("OPENROUTER_API_KEY", "k")
    p = OpenAICompatibleProvider("openrouter", default_config().providers["openrouter"])
    route = respx.post("https://openrouter.ai/api/v1/chat/completions").mock(
        return_value=httpx.Response(
            200, json={"choices": [{"message": {"content": "ok"}}], "usage": {}}
        )
    )
    await p.complete("z-ai/glm-5.3", [Message("user", "u")], reasoning_effort="low")
    assert json.loads(route.calls[0].request.content)["reasoning_effort"] == "low"
    await p.complete("z-ai/glm-5.3", [Message("user", "u")])
    assert "reasoning_effort" not in json.loads(route.calls[1].request.content)
    await p.aclose()


async def test_the_candidate_sets_the_default_effort_and_the_call_overrides_it():
    cfg = default_config()
    cfg.models.tiers = {
        "tier2": [ModelCandidate(provider="mock", model="m", reasoning_effort="high")]
    }
    mock = MockProvider("mock", script=lambda m, msgs, t: "hi")
    router = ModelRouter(cfg, providers={"mock": mock})
    await router.complete("worker", [Message("user", "u")])
    assert mock.calls[-1]["reasoning_effort"] == "high"  # from the candidate
    await router.complete("worker", [Message("user", "u")], reasoning_effort="low")
    assert mock.calls[-1]["reasoning_effort"] == "low"  # the call wins, like max_tokens


def test_a_model_the_provider_does_not_have_is_told_apart_from_other_errors():
    """OpenRouter answers 400 with a sentence, not 404, so a status check alone misses it."""
    assert model_not_found(LLMError("x/y is not a valid model ID", status=400))
    assert model_not_found(LLMError("No endpoints found for a/b", status=400))
    assert model_not_found(LLMError("modelo sumiu", status=404))
    assert not model_not_found(LLMError("invalid api key", status=400))
    assert not model_not_found(LLMError("overloaded", status=503))


async def test_a_call_that_never_ends_gives_way_to_the_next_model():
    """The HTTP timeout is per read; a server that keeps a request alive never trips it. A call
    now has a wall-clock limit and the next model gets the turn."""
    import asyncio

    class Hung(MockProvider):
        async def complete(self, model, messages, **kw):
            await super().complete(model, messages, **kw)
            await asyncio.sleep(3600)

    cfg = two_provider_matrix()
    cfg.models.call_timeout_s = 0.05
    hung = Hung("gemini")
    router = ModelRouter(
        cfg, providers={"gemini": hung, "deepseek": MockProvider("deepseek", script=scripted)}
    )
    rc = await router.complete("worker", [Message("user", "x")])
    assert rc.candidate.provider == "deepseek" and len(hung.calls) == 1
    await router.complete("worker", [Message("user", "y")])
    assert len(hung.calls) == 1  # rested, not asked again right away


async def test_the_router_reports_a_missing_model_once_and_falls_through():
    """A wrong name cannot be fixed by retrying: the candidate is skipped and said out loud."""
    cfg = two_provider_matrix()
    gone: list[tuple[str, str]] = []
    bad = MockProvider(
        "gemini",
        script=lambda *a: LLMError("gemini-3.5-flash-lite is not a valid model ID", status=400),
    )
    router = ModelRouter(
        cfg,
        providers={"gemini": bad, "deepseek": MockProvider("deepseek", script=scripted)},
        on_model_gone=lambda cand, detail: gone.append((cand.provider, cand.model)),
        max_retries=2,
    )
    rc = await router.complete("worker", [Message("user", "x")])
    assert rc.candidate.provider == "deepseek"  # fell through to the next candidate
    assert gone == [("gemini", "gemini-3.5-flash-lite")]  # said once, not once per retry
    assert len(bad.calls) == 1  # and not retried: a name does not get better on the second try


def _cut_until(budget_needed: int, provider: str = "deepseek"):
    """A model that needs `budget_needed` output tokens: below that it stops at the limit."""

    class Needy(MockProvider):
        async def complete(self, model, messages, **kw):
            await super().complete(model, messages, **kw)
            done = kw["max_tokens"] >= budget_needed
            return LLMResponse(
                content='{"ok": true}' if done else '{"plan": "meio',
                tool_calls=[],
                model=model,
                provider=provider,
                input_tokens=100,
                output_tokens=min(kw["max_tokens"], budget_needed),
                finish_reason="stop" if done else "length",
            )

    return Needy(provider)


async def test_the_output_room_is_a_backstop_set_by_the_effort():
    """ADR-0016: a call pays only for what it writes, so the room only decides when it is cut.
    The smoke run's plan needed ~20k tokens and was cut at 4k, 8k and 16k."""
    cfg = single_provider_config()
    prov = MockProvider("deepseek", script=scripted)
    router = ModelRouter(cfg, providers={"deepseek": prov})
    for complexity in ("SIMPLE", "STANDARD", "COMPLEX"):  # the story's size no longer sizes it
        await router.complete("architect", [Message("user", "x")], complexity=complexity)
        assert prov.calls[-1]["max_tokens"] == 96000, complexity
    await router.complete(
        "deployer", [Message("user", "x")], max_tokens=400, reasoning_effort="low"
    )
    assert prov.calls[-1]["max_tokens"] == 16384  # an old small cap is a floor, not the room
    await router.complete(
        "worker", [Message("user", "x")], max_tokens=40000, reasoning_effort="low"
    )
    assert prov.calls[-1]["max_tokens"] == 40000  # a call that writes whole files asks for more
    capped = ModelCandidate(provider="deepseek", model="deepseek-chat", max_output_tokens=32768)
    for cluster in cfg.models.matrix:
        cfg.models.matrix[cluster]["tier2"] = [capped]
    await router.complete("worker", [Message("user", "x")])
    assert prov.calls[-1]["max_tokens"] == 32768  # the founder's cap for a model
    for cluster in cfg.models.matrix:
        cfg.models.matrix[cluster]["tier2"] = [
            capped.model_copy(update={"max_output_tokens": None})
        ]
    cfg.models.max_output_ceiling = 5000
    await router.complete("worker", [Message("user", "x")])
    assert prov.calls[-1]["max_tokens"] == 5000  # never past the ceiling



async def test_a_model_that_takes_more_than_the_ceiling_starts_with_its_own_limit():
    """SP-024 (tamagotchi): Claude at `max` effort spent all of a 96k ceiling thinking, every
    cut, with its 128k unused. A slot's limit above the ceiling is the room it starts and grows to;
    a light call keeps its small room."""
    cfg = single_provider_config()
    prov = MockProvider("deepseek", script=scripted)
    router = ModelRouter(cfg, providers={"deepseek": prov})
    big = ModelCandidate(provider="deepseek", model="deepseek-chat", max_output_tokens=128000)
    for cluster in cfg.models.matrix:
        cfg.models.matrix[cluster]["tier2"] = [big]
    await router.complete("worker", [Message("user", "x")])
    assert prov.calls[-1]["max_tokens"] == 128000
    await router.complete("worker", [Message("user", "x")], reasoning_effort="low")
    assert prov.calls[-1]["max_tokens"] == 16384


async def test_a_cut_grows_past_the_ceiling_up_to_the_slots_own_limit():
    cfg = _small_rooms(single_provider_config(), full=4096, ceiling=8192)
    big = ModelCandidate(provider="deepseek", model="deepseek-chat", max_output_tokens=20000)
    for cluster in cfg.models.matrix:
        cfg.models.matrix[cluster]["tier2"] = [big]
    cfg.models.full_output_tokens = 4096
    prov = _cut_until(15000)
    router = ModelRouter(cfg, providers={"deepseek": prov})
    rc = await router.complete("worker", [Message("user", "x")], reasoning_effort="low")
    assert not rc.response.truncated
    assert [c["max_tokens"] for c in prov.calls] == [4096, 8192, 16384]

def _small_rooms(cfg, full: int = 4096, ceiling: int = 32768):
    cfg.models.full_output_tokens = full
    cfg.models.light_output_tokens = full
    cfg.models.max_output_ceiling = ceiling
    return cfg


async def test_a_cut_answer_is_retried_with_more_room_and_every_call_is_metered():
    """S-002 in `contas`: the Architect stopped at exactly 4096 tokens twice and the story
    died as 'not valid JSON'. A cut answer is retried with twice the room."""
    cfg = _small_rooms(single_provider_config())
    store = Store(":memory:")
    prov = _cut_until(9000)
    router = ModelRouter(cfg, tracker=CostTracker(store, cfg, "f"), providers={"deepseek": prov})
    rc = await router.complete(
        "architect", [Message("user", "x")], story_id="S-2", complexity="SIMPLE"
    )
    assert rc.response.text == '{"ok": true}' and not rc.response.truncated
    assert [c["max_tokens"] for c in prov.calls] == [4096, 8192, 16384]
    assert store.usage_totals("f")["calls"] == 3  # the cut answers were paid for too


async def test_the_budget_that_fitted_after_a_cut_is_where_the_next_call_starts():
    """`contas`, 2026-09-30: the Worker's self-check was cut on every task and only fitted at
    twice or four times the room, paying for one or two discarded calls each time."""
    cfg = _small_rooms(single_provider_config(), full=900)
    prov = _cut_until(3000)
    router = ModelRouter(cfg, providers={"deepseek": prov})
    await router.complete("worker", [Message("user", "x")], complexity="SIMPLE")
    assert [c["max_tokens"] for c in prov.calls] == [900, 1800, 3600]
    await router.complete("worker", [Message("user", "y")], complexity="SIMPLE")
    assert prov.calls[-1]["max_tokens"] == 3600 and len(prov.calls) == 4
    await router.complete("architect", [Message("user", "z")], complexity="SIMPLE")
    assert prov.calls[4]["max_tokens"] == 900  # another role learns on its own


class _Overthinker(MockProvider):
    """Thinks through any room it is given (the smoke run's Architect, 2026-09-30)."""

    async def complete(self, model, messages, **kw):  # type: ignore[override]
        self.calls.append({"model": model, **kw})
        return LLMResponse(
            content="",
            tool_calls=[],
            model=model,
            provider=self.name,
            input_tokens=100,
            output_tokens=kw["max_tokens"],
            reasoning_tokens=kw["max_tokens"],
            finish_reason="length",
        )


async def test_a_cut_never_lowers_the_effort_and_gives_up_plainly_at_the_ceiling():
    """ADR-0016: the effort was chosen for what the call decides; a cut gets room, never less
    thinking. At the ceiling the call falls through, and the founder hears it plainly."""
    cfg = _small_rooms(single_provider_config(), full=1000, ceiling=4000)
    prov = _Overthinker("deepseek")
    events: list[tuple[str, dict]] = []
    router = ModelRouter(
        cfg, providers={"deepseek": prov}, on_event=lambda t, **kw: events.append((t, kw))
    )
    with pytest.raises(LLMError, match="resposta cortada") as exc:
        await router.complete("architect", [Message("user", "x")], complexity="SIMPLE")
    assert exc.value.retryable is False  # waiting would not make the answer fit
    assert [(c["max_tokens"], c["reasoning_effort"]) for c in prov.calls] == [
        (1000, ""),
        (2000, ""),
        (4000, ""),
    ]
    assert [t for t, _ in events] == ["llm.cut", "llm.cut", "llm.fallthrough"]  # one, no rest


async def test_a_low_call_stays_low_when_it_is_cut():
    cfg = _small_rooms(single_provider_config(), full=1000, ceiling=2000)
    prov = _Overthinker("deepseek")
    router = ModelRouter(cfg, providers={"deepseek": prov})
    with pytest.raises(LLMError):
        await router.complete("worker", [Message("user", "x")], reasoning_effort="low")
    assert {c["reasoning_effort"] for c in prov.calls} == {"low"}


def test_a_lifted_call_goes_one_tier_above_and_tier_one_stays():
    cfg = two_provider_matrix()
    router = ModelRouter(cfg, providers={})
    assert router.candidates("worker", lift=True)[0] == "tier1"
    assert router.candidates("worker", tier_override="tier1", lift=True)[0] == "tier1"
    assert router.candidates("worker", tier_override="tier3", lift=True)[0] == "tier2"
    assert router.candidates("worker")[0] == "tier2"


def test_a_declared_task_wins_over_the_story_complexity():
    """Cost review 2026-10-03: the PO's spec review stays on tier 2 on a COMPLEX story, the plan
    climbs only there, and SIMPLE never runs above tier 2."""
    router = ModelRouter(two_provider_matrix(), providers={})
    tier = lambda *a, **k: router.candidates(*a, **k)[0]  # noqa: E731
    assert tier("product_owner", complexity="COMPLEX") == "tier1"  # undeclared: still lifted
    # a declared task without the complexity rule stays where it is (spec_review got it, ADR-0063)
    assert tier("product_owner", complexity="COMPLEX", task="product_owner.card_review") == "tier2"
    assert tier("architect", complexity="STANDARD", task="architect.plan") == "tier2"
    assert tier("architect", complexity="COMPLEX", task="architect.plan") == "tier1"
    assert tier("architect", complexity="SIMPLE") == "tier2"
    # founder text moved to tier 2 when the bench measured the free tier on it (revision 6)
    assert tier("deployer", complexity="SIMPLE", task="deployer.summary") == "tier2"


async def test_a_free_tier_call_falls_to_tier_two_when_no_free_model_answers():
    cfg = two_provider_matrix()
    cfg.models.tiers["tier3"] = [ModelCandidate(provider="free", model="x:free")]
    asked: list[str] = []

    def rate_limited(model, messages, tools):
        asked.append(model)
        return QuotaExhausted("cota", status=429, retry_after=30)

    router = ModelRouter(
        cfg,
        providers={
            "free": MockProvider("free", script=rate_limited),
            "deepseek": MockProvider("deepseek", script=scripted),
            "gemini": MockProvider("gemini", script=scripted),
        },
        max_retries=0,
    )
    rc = await router.complete("deployer", [Message("user", "x")], tier_override="tier3")
    # no waiting on the free model's 30 s limit: tier 2 answered on the same call
    assert asked == ["x:free"] and rc.tier == "tier2"
    assert rc.response.text == "gemini-3.5-flash-lite says hi"


async def test_a_spent_budget_keeps_every_call_on_the_free_tier():
    """`on_exceed: tier3` is the founder choosing free models: no quiet fall back to paid ones."""
    cfg = two_provider_matrix()
    cfg.models.tiers["tier3"] = [ModelCandidate(provider="free", model="x:free")]
    router = ModelRouter(
        cfg,
        providers={
            "free": MockProvider("free", script=lambda *a: LLMError("boom")),
            "deepseek": MockProvider("deepseek", script=scripted),
        },
        max_retries=0,
    )
    router.budget_downgrade = lambda: True  # type: ignore[method-assign]
    with pytest.raises(LLMError):
        await router.complete("deployer", [Message("user", "x")], task="deployer.summary")


def byok_config():
    from loompa.config.schema import ALL_CLUSTERS

    cfg = default_config()
    tier = [
        ModelCandidate(provider="openrouter", model="xiaomi/mimo-v2.6-pro"),
        ModelCandidate(provider="openrouter", model="z-ai/glm-5.3-flash"),
    ]
    cfg.models.tiers = {t: list(tier) for t in ("tier1", "tier2", "tier3")}
    cfg.models.matrix = {c: {t: list(tier) for t in cfg.models.tiers} for c in ALL_CLUSTERS}
    return cfg


def test_a_maker_key_puts_its_own_api_in_front_of_openrouter():
    """BYOK (2026-10-03): with XIAOMI_API_KEY set, MiMo goes to Xiaomi first; the other models,
    and every model while no key is set, stay on OpenRouter as before."""
    cfg = byok_config()
    plain = ModelRouter(cfg, providers={}, secrets={})
    assert [c.provider for c in plain.direct_first(cfg.models.tiers["tier2"])] == [
        "openrouter",
        "openrouter",
    ]
    router = ModelRouter(cfg, providers={}, secrets={"XIAOMI_API_KEY": "sk-x"})
    cands = router.direct_first(cfg.models.tiers["tier2"])
    assert [(c.provider, c.model) for c in cands] == [
        ("xiaomi", "mimo-v2.6-pro"),
        ("openrouter", "xiaomi/mimo-v2.6-pro"),
        ("openrouter", "z-ai/glm-5.3-flash"),
    ]
    # an effort the maker's API was not confirmed to take keeps the call on OpenRouter
    cfg.providers["xiaomi"].takes_effort = False
    assert [c.provider for c in router.direct_first(cfg.models.tiers["tier2"], "low")] == [
        "openrouter",
        "openrouter",
    ]
    # Xiaomi's measured list: low goes direct, minimal (a 400 there) stays on OpenRouter
    cfg.providers["xiaomi"].takes_effort = ["low", "medium", "high"]
    assert router.direct_first(cfg.models.tiers["tier2"], "low")[0].provider == "xiaomi"
    assert router.direct_first(cfg.models.tiers["tier2"], "minimal")[0].provider == "openrouter"


async def test_the_makers_api_failing_falls_back_to_openrouter_and_is_metered_at_its_price():
    cfg = byok_config()
    store = Store(":memory:")
    down = MockProvider("xiaomi", script=lambda *a: LLMError("502", retryable=False))
    router = ModelRouter(
        cfg,
        tracker=CostTracker(store, cfg, "f"),
        providers={"xiaomi": down, "openrouter": MockProvider("openrouter", script=scripted)},
        secrets={"XIAOMI_API_KEY": "sk-x"},
        max_retries=0,
    )
    rc = await router.complete("worker", [Message("user", "x")])
    assert len(down.calls) == 1 and rc.candidate.provider == "openrouter"
    router._providers["xiaomi"] = MockProvider("xiaomi", script=scripted)
    router._cooldown.clear()
    rc = await router.complete("worker", [Message("user", "x" * 4000)])
    assert rc.candidate.model == "mimo-v2.6-pro" and rc.cost_usd > 0
    assert cfg.price_for("mimo-v2.6-pro").cached_input < cfg.price_for("mimo-v2.6-pro").input


def test_ops_does_not_wait_out_a_cut_answer_and_says_why_in_plain_words():
    from loompa.agents.ops import triage
    from loompa.comms import audit_executive_text

    t = triage(LLMError("resposta cortada: deepseek/x: 32768 tokens (resposta cortada no limite)"))
    assert not t.transient and "tamanho máximo" in t.cause
    assert audit_executive_text(t.cause) == []


async def test_a_retried_error_is_an_event_not_a_silent_restart():
    """contas Sprint 2: a stream dropped after 15 min of the Product Owner's reasoning restarted
    from zero on the same model, and nothing recorded why."""
    cfg = single_provider_config()
    seen: list[tuple[str, dict]] = []
    flaky = iter([LLMError("deepseek: conexão encerrada no meio da resposta", retryable=True)])

    def script(*_a):
        err = next(flaky, None)
        if err is not None:
            raise err
        return '{"ok": true}'

    router = ModelRouter(
        cfg,
        providers={"deepseek": MockProvider("deepseek", script=script)},
        on_event=lambda t, **kw: seen.append((t, kw)),
    )
    rc = await router.complete("product_owner", [Message("user", "x")], story_id="S-44")
    assert rc.response.text == '{"ok": true}'
    (retry,) = [kw for t, kw in seen if t == "llm.retry"]
    assert retry["story_id"] == "S-44" and "encerrada" in retry["error"] and "lost_s" in retry
    await router.aclose()


async def test_a_candidate_that_ran_away_for_a_role_goes_last_for_that_role():
    """contas Sprint 2: the Product Owner's first candidate thought to the ceiling on most calls
    (one spec review took 44 min) while the next one in the tier answered in about a minute. It
    rests from the second runaway in an hour: SP-039's SF-058 rested MiMo Flash after one loop
    and the Worker's next 141 calls went to Claude Haiku, ten times the price."""
    cfg = _small_rooms(two_provider_matrix(), full=1000, ceiling=2000)
    runaway = _Overthinker("gemini")
    good = MockProvider("deepseek", script=lambda *a: '{"ok": true}')
    events: list[tuple[str, dict]] = []
    router = ModelRouter(
        cfg,
        providers={"gemini": runaway, "deepseek": good},
        on_event=lambda t, **kw: events.append((t, kw)),
    )
    await router.complete("product_owner", [Message("user", "a")])
    assert runaway.calls and not [t for t, _ in events if t == "llm.rested"]  # one is a bad call
    await router.complete("product_owner", [Message("user", "a2")])
    tried = len(runaway.calls)
    assert [kw["role"] for t, kw in events if t == "llm.rested"] == ["product_owner"]
    rc = await router.complete("product_owner", [Message("user", "b")])
    assert rc.candidate.provider == "deepseek" and len(runaway.calls) == tried  # tried last now
    await router.complete("worker", [Message("user", "c")])
    assert len(runaway.calls) > tried  # another role keeps the tier's order


def test_a_rest_survives_an_engine_restart():
    from datetime import UTC, datetime, timedelta

    router = ModelRouter(two_provider_matrix(), providers={})
    now = datetime.now(UTC)
    router.remember_rested(
        [
            {
                "created_at": (now - timedelta(minutes=10)).isoformat(),
                "payload": {"model": "gemini/gemini-3.5-flash-lite", "role": "product_owner"},
            },
            {
                "created_at": (now - timedelta(hours=2)).isoformat(),
                "payload": {"model": "deepseek/deepseek-chat", "role": "worker"},
            },
        ],
        now.isoformat(),
    )
    assert ("gemini/gemini-3.5-flash-lite", "product_owner") in router._rested
    assert ("deepseek/deepseek-chat", "worker") not in router._rested  # an old rest is over


def test_each_slot_picks_its_route_to_a_model_the_maker_also_serves():
    """Plan 9.6: auto = maker first, OpenRouter as the reserve of the same model; openrouter =
    never the maker; direct = never OpenRouter, at the maker's effort, skipped without its key.
    The factory's default route covers every slot without one."""
    cfg = byok_config()
    cfg.providers["xiaomi"].takes_effort = False
    tier = cfg.models.tiers["tier2"]
    router = ModelRouter(cfg, providers={}, secrets={"XIAOMI_API_KEY": "sk-x"})

    def route(slot: str, effort: str | None = None) -> list[tuple[str, str, bool]]:
        cands = [tier[0].model_copy(update={"route": slot}), tier[1]]
        return [(c.provider, c.model, c.plain_effort) for c in router.direct_first(cands, effort)]

    glm = ("openrouter", "z-ai/glm-5.3-flash", False)
    assert route("openrouter") == [("openrouter", "xiaomi/mimo-v2.6-pro", False), glm]
    assert route("direct") == [("xiaomi", "mimo-v2.6-pro", False), glm]
    assert route("direct", "low") == [("xiaomi", "mimo-v2.6-pro", True), glm]
    assert route("auto", "low") == [("openrouter", "xiaomi/mimo-v2.6-pro", False), glm]
    cfg.models.default_route = "openrouter"
    assert route("")[0] == ("openrouter", "xiaomi/mimo-v2.6-pro", False)
    assert route("auto")[0] == ("xiaomi", "mimo-v2.6-pro", False)  # the slot's own choice wins
    keyless = ModelRouter(cfg, providers={}, secrets={})
    cands = [tier[0].model_copy(update={"route": "direct"}), tier[1]]
    assert [c.model for c in keyless.direct_first(cands)] == ["z-ai/glm-5.3-flash"]


async def test_a_direct_slot_calls_the_maker_without_an_effort_it_does_not_take():
    cfg = byok_config()
    cfg.providers["xiaomi"].takes_effort = False
    for t in cfg.models.tiers.values():
        t[0] = t[0].model_copy(update={"route": "direct"})
    for c in cfg.models.matrix.values():
        for t in c.values():
            t[0] = t[0].model_copy(update={"route": "direct"})
    maker = MockProvider("xiaomi", script=scripted)
    router = ModelRouter(
        cfg,
        providers={"xiaomi": maker, "openrouter": MockProvider("openrouter", script=scripted)},
        secrets={"XIAOMI_API_KEY": "sk-x"},
        max_retries=0,
    )
    rc = await router.complete("worker", [Message("user", "x")], reasoning_effort="low")
    assert rc.candidate.provider == "xiaomi" and maker.calls[0]["reasoning_effort"] == ""


async def test_a_fixed_slot_runs_every_call_at_its_own_effort():
    """Plan 9.4 (2026-10-04): a rating is only true at the effort it was measured at, so a slot
    filled from the AA suggestion ignores the per-task effort; an automatic slot keeps it."""
    from loompa.llm.router import slot_effort

    fixed = ModelCandidate(
        provider="openrouter", model="m", reasoning_effort="high", effort_mode="fixed"
    )
    auto = ModelCandidate(provider="openrouter", model="m", reasoning_effort="high")
    assert slot_effort(fixed, "low") == "high" and slot_effort(fixed, None) == "high"
    assert slot_effort(auto, "low") == "low" and slot_effort(auto, None) == "high"
    # the founder's switch for a role wins over a fixed slot (worker.thinking_off, 22/11)
    assert slot_effort(fixed, "none") == "none" and slot_effort(auto, "none") == "none"
    off = ModelCandidate(
        provider="openrouter", model="m", reasoning_effort="none", effort_mode="fixed"
    )
    assert slot_effort(off, "max") == "none"
    cfg = byok_config()
    for tiers in [cfg.models.tiers, *cfg.models.matrix.values()]:
        for t in tiers:
            tiers[t] = [
                c.model_copy(update={"reasoning_effort": "medium", "effort_mode": "fixed"})
                for c in tiers[t]
            ]
    seen = MockProvider("openrouter", script=scripted)
    router = ModelRouter(cfg, providers={"openrouter": seen}, secrets={}, max_retries=0)
    await router.complete("worker", [Message("user", "x")], reasoning_effort="low")
    assert seen.calls[0]["reasoning_effort"] == "medium"


def test_revision_six_moves_the_founder_text_off_the_free_tier_but_keeps_a_choice():
    from loompa.config.store import _upgrade

    data = _upgrade(
        {
            "revision": 5,
            "models": {
                "role_tasks": {
                    "deployer.summary": "tier3",
                    "master.wording": "tier3",
                    "master.exec_options": "tier1",  # someone chose it: kept
                    "architect.plan": "tier2",
                }
            },
        }
    )
    tasks = data["models"]["role_tasks"]
    assert "deployer.summary" not in tasks and "master.wording" not in tasks
    # revision 8 drops a saved tier equal to the task's default (ADR-0063 §1)
    assert tasks["master.exec_options"] == "tier1" and "architect.plan" not in tasks


def _one_account_two_models():
    from loompa.config.schema import ALL_CLUSTERS

    cfg = default_config()
    tier = [
        ModelCandidate(provider="xiaomi", model="mimo-v2.6-flash"),
        ModelCandidate(provider="xiaomi", model="mimo-v2.6-pro"),
        ModelCandidate(provider="deepseek", model="deepseek-chat"),
    ]
    cfg.models.tiers = {t: list(tier) for t in ("tier1", "tier2", "tier3")}
    cfg.models.matrix = {c: {t: list(tier) for t in cfg.models.tiers} for c in ALL_CLUSTERS}
    return cfg


async def test_an_account_with_no_credit_is_skipped_for_hours_and_told_once():
    """tamagotchi, 07/10: Xiaomi's account ran out of credit and answered 402 to 256 calls in two
    days, retried every 5 minutes as if it were a rate limit, and nobody was told."""
    cfg = _one_account_two_models()
    told: list[tuple[str, str]] = []
    events: list[tuple[str, dict]] = []
    empty = MockProvider(
        "xiaomi",
        script=lambda *a: QuotaExhausted(
            "xiaomi/mimo-v2.6-flash: cota/limite (402): Insufficient balance", status=402
        ),
    )
    router = ModelRouter(
        cfg,
        providers={"xiaomi": empty, "deepseek": MockProvider("deepseek", script=scripted)},
        on_billing=lambda p, d: told.append((p, d)),
        on_event=lambda t, **kw: events.append((t, kw)),
        max_retries=0,
    )
    rc = await router.complete("worker", [Message("user", "x")])
    assert rc.candidate.provider == "deepseek"
    # one refusal stands for the whole account: its other model is not tried
    assert [c["model"] for c in empty.calls] == ["mimo-v2.6-flash"]
    for _ in range(3):
        await router.complete("worker", [Message("user", "x")])
    assert len(empty.calls) == 1
    assert [p for p, _ in told] == ["xiaomi"] and "Insufficient balance" in told[0][1]
    (billing,) = [kw for t, kw in events if t == "llm.billing"]
    assert billing["provider"] == "xiaomi" and billing["paused_s"] == cfg.models.billing_pause_s
    reasons = [kw["reason"] for t, kw in events if t == "llm.fallthrough"]
    assert reasons == ["billing"]
    # a saved setting (a new key, a topped-up account) tries it again at once
    router.reset_providers()
    router._providers["xiaomi"] = empty
    await router.complete("worker", [Message("user", "x")])
    assert len(empty.calls) == 2



async def test_each_refusal_in_a_row_doubles_the_no_credit_pause():
    """tamagotchi SP-024: Xiaomi refused every half hour all day long. The pause doubles while the
    account keeps refusing, up to six hours, and a saved setting still tries it at once."""
    cfg = _one_account_two_models()
    events: list[tuple[str, dict]] = []
    empty = MockProvider(
        "xiaomi",
        script=lambda *a: QuotaExhausted("cota/limite (402): Insufficient balance", status=402),
    )
    router = ModelRouter(
        cfg,
        providers={"xiaomi": empty, "deepseek": MockProvider("deepseek", script=scripted)},
        on_event=lambda t, **kw: events.append((t, kw)),
        max_retries=0,
    )
    for _ in range(6):
        await router.complete("worker", [Message("user", "x")])
        router._unpaid["xiaomi"] = 0.0  # the pause is over
    pauses = [kw["paused_s"] for t, kw in events if t == "llm.billing"]
    base = cfg.models.billing_pause_s
    assert pauses == [base, base * 2, base * 4, base * 8, 6 * 3600.0, 6 * 3600.0]
    router.reset_providers()
    router._providers["xiaomi"] = empty
    await router.complete("worker", [Message("user", "x")])
    assert [kw["paused_s"] for t, kw in events if t == "llm.billing"][-1] == base

@respx.mock
async def test_the_key_check_tells_an_empty_account_from_a_rate_limit():
    from loompa.llm import probe_provider

    cfg = _one_account_two_models()
    cfg.providers["xiaomi"].stream = False
    url = cfg.providers["xiaomi"].base_url.rstrip("/") + "/chat/completions"
    respx.post(url).respond(402, json={"error": {"message": "Insufficient balance"}})
    r = await probe_provider(cfg, "xiaomi", secrets={"XIAOMI_API_KEY": "sk-x"})
    assert not r.ok and "sem saldo" in r.detail
    respx.post(url).respond(429, json={"error": {"message": "slow down"}})
    r = await probe_provider(cfg, "xiaomi", secrets={"XIAOMI_API_KEY": "sk-x"})
    assert r.ok and "limite de uso" in r.detail


@respx.mock
async def test_a_tool_call_storm_sends_the_same_model_through_another_upstream():
    """tamagotchi 08-09/10: 32 answers of 2,500 to 5,300 tool calls, all from the Makora
    upstream of mimo-v2.6-flash, the other seven upstreams never did it (ADR-0036 §2)."""
    from loompa.llm.router import UPSTREAM_REST_S

    cfg = byok_config()
    cfg.providers["openrouter"].stream = False
    calls = [
        {
            "id": f"c{i}",
            "type": "function",
            "function": {"name": "read_file", "arguments": '{"path": "a.py"}'},
        }
        for i in range(60)
    ]
    storm = {
        "model": "xiaomi/mimo-v2.6-pro",
        "provider": "Makora",
        "choices": [{"finish_reason": "tool_calls", "message": {"tool_calls": calls}}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 96000},
    }
    ok = {**OPENAI_OK, "provider": "DeepInfra"}
    route = respx.post("https://openrouter.ai/api/v1/chat/completions").mock(
        side_effect=[httpx.Response(200, json=storm), httpx.Response(200, json=ok)]
    )
    events: list[tuple[str, dict]] = []
    router = ModelRouter(
        cfg,
        secrets={"OPENROUTER_API_KEY": "k"},
        on_event=lambda t, **kw: events.append((t, kw)),
    )
    rc = await router.complete("worker", [Message("user", "x")], story_id="S-82")
    assert rc.candidate.model == "xiaomi/mimo-v2.6-pro" and len(rc.response.tool_calls) == 1
    sent = [json.loads(c.request.content) for c in route.calls]
    assert "provider" not in sent[0] and sent[1]["provider"] == {"ignore": ["makora"]}
    (storm_ev,) = [kw for t, kw in events if t == "llm.storm"]
    assert storm_ev["served_by"] == "Makora" and storm_ev["calls"] == 60
    (avoided,) = [kw for t, kw in events if t == "llm.upstream_avoided"]
    assert avoided["upstream"] == "makora" and avoided["rest_s"] == UPSTREAM_REST_S
    route.side_effect = None
    route.return_value = httpx.Response(200, json=ok)
    await router.complete("architect", [Message("user", "y")])
    assert json.loads(route.calls[-1].request.content)["provider"] == {"ignore": ["makora"]}
    # a restarted engine keeps it out (`llm.upstream_avoided` events of the last hours)
    from datetime import UTC, datetime

    again = ModelRouter(cfg, providers={})
    now = datetime.now(UTC).isoformat()
    again.remember_rested(
        [{"type": "llm.upstream_avoided", "created_at": now, "payload": avoided}], now
    )
    assert again._skipped_upstreams("openrouter") == ["makora"]
    await router.aclose()


@respx.mock
async def test_an_upstream_that_bills_more_tokens_than_characters_sent_is_left_out():
    """tamagotchi SF-054 (SP-036): Novita billed MiMo Pro 363k input tokens for a 180k-character
    prompt that DeepInfra counted as 46k; every call of the task paid about eight times."""
    cfg = byok_config()
    cfg.providers["openrouter"].stream = False

    def answer(upstream: str, prompt_tokens: int) -> httpx.Response:
        usage = {"prompt_tokens": prompt_tokens, "completion_tokens": 5}
        return httpx.Response(200, json={**OPENAI_OK, "provider": upstream, "usage": usage})

    route = respx.post("https://openrouter.ai/api/v1/chat/completions").mock(
        side_effect=[answer("Novita", 70_000), answer("DeepInfra", 9_000), answer("Novita", 50)]
    )
    events: list[tuple[str, dict]] = []
    router = ModelRouter(
        cfg,
        secrets={"OPENROUTER_API_KEY": "k"},
        on_event=lambda t, **kw: events.append((t, kw)),
    )
    prompt = [Message("user", "palavra " * 5000)]  # 40k characters
    rc = await router.complete("worker", prompt, story_id="SF-054")
    assert rc.response.served_by == "Novita"  # already paid: the answer is used
    (over,) = [kw for t, kw in events if t == "llm.overcounted"]
    assert over["served_by"] == "Novita" and over["tokens"] == 70_000 and over["chars"] == 40_000
    await router.complete("worker", prompt, story_id="SF-054")
    assert json.loads(route.calls[1].request.content)["provider"] == {"ignore": ["novita"]}
    # a short prompt is not judged: its fixed wrapping can outweigh the text
    events.clear()
    await router.complete("architect", [Message("user", "oi")])
    assert not [kw for t, kw in events if t == "llm.overcounted"]
    await router.aclose()


async def test_an_answer_that_fills_the_output_room_on_a_tool_call_is_a_cut():
    """A storm on tamagotchi ended at exactly 96000 tokens reported as `tool_calls`; an answer
    that says it stopped is believed (some providers leave reasoning out of `max_tokens`)."""
    cfg = _small_rooms(single_provider_config(), full=1000, ceiling=1000)

    def full(model, messages, tools):
        return LLMResponse(
            content="x" * 10,
            tool_calls=[],
            model=model,
            provider="deepseek",
            input_tokens=10,
            output_tokens=1000,
            finish_reason=finish[0],
        )

    finish = ["tool_calls"]
    router = ModelRouter(
        cfg, providers={"deepseek": MockProvider("deepseek", script=full)}, max_retries=0
    )
    with pytest.raises(LLMError, match="cortada"):
        await router.complete("worker", [Message("user", "x")])
    finish[0] = "stop"
    router._rested.clear()
    rc = await router.complete("worker", [Message("user", "x")])
    assert rc.response.output_tokens == 1000


async def test_a_failed_first_candidate_hands_the_call_on_at_once_and_rests():
    """The Founder, 19/10: the first in line that fails is not retried while another is ready.
    The call goes to the next one on the first error, and the first is tried again after a rest."""
    cfg = two_provider_matrix()
    down = MockProvider(
        "gemini", script=lambda *a: LLMError("gemini: 503 upstream down", retryable=True)
    )
    router = ModelRouter(
        cfg,
        providers={"gemini": down, "deepseek": MockProvider("deepseek", script=scripted)},
        max_retries=2,
    )
    rc = await router.complete("worker", [Message("user", "x")])
    assert rc.candidate.provider == "deepseek" and len(down.calls) == 1  # no retries on it
    await router.complete("worker", [Message("user", "x")])
    assert len(down.calls) == 1  # resting
    router._cooldown.clear()  # the rest is over
    await router.complete("worker", [Message("user", "x")])
    assert len(down.calls) == 2


async def test_no_connection_retries_the_same_model_when_the_backup_shares_its_provider():
    """SP-039: the Mac woke offline; one ConnectError rested MiMo for five minutes and the Worker
    ran on Claude Haiku through the same OpenRouter, ten times the price. A backup through the
    same provider fails the same way: the call is tried again here and nothing rests."""
    from loompa.config.schema import ALL_CLUSTERS, ModelCandidate

    cfg = two_provider_matrix()
    tier2 = [ModelCandidate(provider="deepseek", model=m) for m in ("cheap", "dear")]
    cfg.models.tiers["tier2"] = tier2
    cfg.models.matrix = {c: {**cfg.models.matrix[c], "tier2": list(tier2)} for c in ALL_CLUSTERS}
    offline = iter(
        [LLMError("deepseek: falha de rede (ConnectError)", retryable=True, offline=True)]
    )

    def wake(model, *a):
        return (next(offline, None) if model == "cheap" else None) or scripted(model, *a)

    deep = MockProvider("deepseek", script=wake)
    router = ModelRouter(cfg, providers={"deepseek": deep}, max_retries=2)
    rc = await router.complete("worker", [Message("user", "x")])
    assert rc.candidate.model == "cheap" and len(deep.calls) == 2
    assert not router._cooldown


async def test_the_last_candidate_still_retries_its_own_errors():
    cfg = two_provider_matrix()
    flaky = iter([LLMError("deepseek: conexão encerrada", retryable=True)])

    def once(*a):
        return next(flaky, None) or scripted(*a)

    gone = MockProvider("gemini", script=lambda *a: LLMError("gemini: 400 bad", status=400))
    deep = MockProvider("deepseek", script=once)
    router = ModelRouter(cfg, providers={"gemini": gone, "deepseek": deep}, max_retries=2)
    rc = await router.complete("worker", [Message("user", "x")])
    assert rc.candidate.provider == "deepseek" and len(deep.calls) == 2


def test_revision_nine_drops_the_six_hour_billing_pause_but_keeps_a_choice():
    from loompa.config.store import _upgrade

    old = _upgrade({"revision": 8, "models": {"billing_pause_s": 21600.0}})
    assert "billing_pause_s" not in old["models"]
    chosen = _upgrade({"revision": 8, "models": {"billing_pause_s": 7200.0}})
    assert chosen["models"]["billing_pause_s"] == 7200.0


def test_a_model_known_to_answer_fast_waits_less_for_its_first_token():
    """SP-032: a call to a model that answers in 2-14 s waited the full 15 minutes in silence."""
    from loompa.llm.router import TOKEN_WAIT_AFTER, TOKEN_WAIT_MIN_S

    cfg = two_provider_matrix()
    router = ModelRouter(cfg, tracker=CostTracker(Store(":memory:"), cfg, "f"), providers={})
    ceiling = cfg.models.stream_token_idle_s
    assert router.token_wait("a/b") == ceiling  # nothing known yet
    router._answer_ms["a/b"] = collections.deque([2_000, 14_000] * (TOKEN_WAIT_AFTER // 2))
    assert router.token_wait("a/b") == TOKEN_WAIT_MIN_S
    router._answer_ms["slow/thinker"] = collections.deque([200_000] * TOKEN_WAIT_AFTER)
    assert router.token_wait("slow/thinker") == min(ceiling, 600.0)


def test_a_word_that_mixes_latin_and_cyrillic_comes_out_latin():
    """SF-059 (SP-039): the plan named the test "festа" with a Cyrillic а."""
    from loompa.llm.providers import extract_json

    got = extract_json('{"name": "festа no dia", "ru": "привет"}')
    assert got == {"name": "festa no dia", "ru": "привет"}  # a Cyrillic word stays as it is
