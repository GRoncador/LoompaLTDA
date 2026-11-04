"""ADR-0016 §4: OpenAI-compatible calls are streamed. The answer is assembled from its chunks,
the timeout is silence instead of duration, and a long call says it is still writing."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator

import httpx
import pytest
import respx

from loompa.config import default_config
from loompa.llm import LLMError, Message, ModelRouter, OpenAICompatibleProvider
from loompa.llm.providers import _StreamedAnswer
from test_engine import factory  # noqa: F401

URL = "https://openrouter.ai/api/v1/chat/completions"
SSE = {"content-type": "text/event-stream"}


def sse(*chunks: dict | str) -> bytes:
    lines = []
    for c in chunks:
        lines.append(c if isinstance(c, str) else "data: " + json.dumps(c))
        lines.append("")
    return ("\n".join(lines) + "\n").encode()


def delta(**d) -> dict:
    return {"model": "z-ai/glm-5.3-flash", "choices": [{"index": 0, "delta": d}]}


ANSWER = sse(
    ": OPENROUTER PROCESSING",
    {**delta(reasoning="Let me "), "provider": "Together"},
    delta(reasoning="think."),
    delta(content="Lendo "),
    delta(
        tool_calls=[
            {
                "index": 0,
                "id": "call_1",
                "type": "function",
                "function": {"name": "read_file", "arguments": '{"pa'},
            }
        ]
    ),
    delta(tool_calls=[{"index": 0, "function": {"arguments": 'th": "a.py"}'}}]),
    {
        "model": "z-ai/glm-5.3-flash",
        "choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}],
    },
    {
        "model": "z-ai/glm-5.3-flash",
        "choices": [],
        "usage": {
            "prompt_tokens": 100,
            "completion_tokens": 40,
            "cost": 0.0012,
            "completion_tokens_details": {"reasoning_tokens": 12},
        },
    },
    "data: [DONE]",
)


@pytest.fixture
def provider(monkeypatch) -> OpenAICompatibleProvider:
    monkeypatch.setenv("OPENROUTER_API_KEY", "k")
    return OpenAICompatibleProvider("openrouter", default_config().providers["openrouter"])


@respx.mock
async def test_a_streamed_answer_is_assembled_from_its_chunks(provider):
    route = respx.post(URL).mock(return_value=httpx.Response(200, headers=SSE, content=ANSWER))
    seen: list[int] = []
    r = await provider.complete(
        "z-ai/glm-5.3-flash", [Message("user", "u")], on_progress=lambda n, now=None: seen.append(n)
    )
    body = json.loads(route.calls[0].request.content)
    assert body["stream"] is True and body["stream_options"] == {"include_usage": True}
    assert r.content == "Lendo " and r.finish_reason == "tool_calls"
    (call,) = r.tool_calls
    assert (call.id, call.name, call.arguments) == ("call_1", "read_file", {"path": "a.py"})
    assert r.served_by == "Together" and r.cost_usd == 0.0012  # the billed cost still arrives
    assert (r.input_tokens, r.output_tokens, r.reasoning_tokens) == (100, 40, 12)
    assert r.raw["choices"][0]["message"]["reasoning"] == "Let me think."  # for the cut tail
    # an estimate per chunk that carried tokens (characters / 4); keep-alives are not progress
    assert (
        len(seen) == 5
        and seen == sorted(seen)
        and seen[-1] == len("Let me think.Lendo " + '{"path": "a.py"}') // 4
    )
    await provider.aclose()


@respx.mock
async def test_a_server_that_answers_whole_is_still_read(provider):
    respx.post(URL).mock(
        return_value=httpx.Response(
            200, json={"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]}
        )
    )
    r = await provider.complete("m", [Message("user", "u")])
    assert r.content == "ok" and r.finish_reason == "stop"
    await provider.aclose()


@respx.mock
async def test_an_error_in_the_middle_of_the_stream_is_an_llm_error(provider):
    body = sse(delta(content="me"), {"error": {"code": 502, "message": "upstream died"}})
    respx.post(URL).mock(return_value=httpx.Response(200, headers=SSE, content=body))
    with pytest.raises(LLMError, match="upstream died") as exc:
        await provider.complete("m", [Message("user", "u")])
    assert exc.value.retryable
    await provider.aclose()


@respx.mock
async def test_a_stream_that_only_keeps_alive_fails_on_silence(provider):
    """A server that keeps the connection open but writes nothing is not progress."""
    provider.token_idle_s = 0.05  # bytes keep coming: the connection is fine, the work is not

    async def keep_alive() -> AsyncIterator[bytes]:
        yield sse(delta(content="a"))
        for _ in range(20):
            await asyncio.sleep(0.02)
            yield b": OPENROUTER PROCESSING\n\n"

    respx.post(URL).mock(return_value=httpx.Response(200, headers=SSE, content=keep_alive()))
    with pytest.raises(LLMError, match="nenhum token") as exc:
        await provider.complete("m", [Message("user", "u")])
    assert exc.value.retryable
    await provider.aclose()


@respx.mock
async def test_a_status_error_is_read_before_the_stream(provider):
    respx.post(URL).mock(return_value=httpx.Response(400, json={"error": {"message": "bad"}}))
    with pytest.raises(LLMError, match="bad") as exc:
        await provider.complete("m", [Message("user", "u")])
    assert exc.value.status == 400
    await provider.aclose()


def test_gemini_and_a_provider_turned_off_are_not_streamed(monkeypatch):
    cfg = default_config()
    assert not OpenAICompatibleProvider("gemini", cfg.providers["gemini"]).streams
    off = cfg.providers["openrouter"].model_copy(update={"stream": False})
    assert not OpenAICompatibleProvider("openrouter", off).streams
    assert OpenAICompatibleProvider("openrouter", cfg.providers["openrouter"]).streams


def test_a_tool_name_sent_whole_twice_is_not_doubled():
    a = _StreamedAnswer()
    for piece in ("read_file", "read_file"):
        a.feed("data: " + json.dumps(delta(tool_calls=[{"index": 0, "function": {"name": piece}}])))
    a.feed("data: " + json.dumps(delta(tool_calls=[{"index": 1, "function": {"name": "run_"}}])))
    a.feed("data: " + json.dumps(delta(tool_calls=[{"index": 1, "function": {"name": "tests"}}])))
    names = [c["function"]["name"] for c in a.as_response()["choices"][0]["message"]["tool_calls"]]
    assert names == ["read_file", "run_tests"]


@respx.mock
async def test_a_long_streamed_call_reports_progress_and_has_no_wall_clock_limit(monkeypatch):
    """The stall watchdog hears `llm.progress`, so a call still writing is never a hang; and
    `call_timeout_s` no longer ends a streamed call that keeps writing."""
    from loompa.llm import router as router_mod

    monkeypatch.setenv("OPENROUTER_API_KEY", "k")
    monkeypatch.setattr(router_mod, "PROGRESS_EVERY_S", 0.0)

    async def slow() -> AsyncIterator[bytes]:
        for word in ("um ", "dois ", "três"):
            await asyncio.sleep(0.03)
            yield sse(delta(content=word))
        yield sse(
            {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": {}},
            "data: [DONE]",
        )

    respx.post(URL).mock(return_value=httpx.Response(200, headers=SSE, content=slow()))
    cfg = default_config()
    cfg.models.call_timeout_s = 10  # the floor; the call below takes ~0.1 s anyway
    events: list[tuple[str, dict]] = []
    router = ModelRouter(cfg, on_event=lambda t, **kw: events.append((t, kw)))
    rc = await router.complete("worker", [Message("user", "u")], story_id="S-1")
    assert rc.response.content == "um dois três"
    progress = [kw for t, kw in events if t == "llm.progress"]
    assert progress and progress[-1]["tokens"] == len("um dois três") // 4
    assert progress[0]["story_id"] == "S-1"
    await router.aclose()


# ----------------------------------------------------------------- the loop detector (ADR-0016 §3)

LANGS = ["lao", "tibetan", "myanmar", "georgian", "armenian", "ethiopic", "cherokee", "khmer"]
LOOP = "".join(
    f"\nPotential issue: The implementation's `media` command doesn't use `{lang}`. Good.\n"
    for lang in LANGS * 30
)


def test_the_smoke_runs_loop_is_caught_and_real_reasoning_is_not():
    from pathlib import Path

    from loompa.llm.providers import repetition

    assert "sentence pattern" in repetition("Let me check the implementation.\n" + LOOP)
    # repetition with no sentence to count is caught by how well it compresses
    assert "compresses" in repetition("pensando de novo sobre o parser sem fim " * 400)
    # real prose of this repository, long and on one subject, is not a loop
    prose = (
        Path(__file__).parents[1] / "docs" / "adr" / "0015-trace-real-cost-and-stall-watchdog.md"
    )
    assert repetition(prose.read_text()) == ""
    assert repetition(LOOP[:3000]) == ""  # too little text to call it a loop
    # contas Sprint 2: the Product Owner cycled over three sentences for 96k tokens; a period
    # inside the quotes splits each in two, so no single pattern reached half the lines
    cycle = "".join(
        f'Need maybe "description" for C1 "{d}." Good.\n\n'
        for d in [
            "A normalização fica isolada para ser usada pelos leitores de CSV e OFX",
            "Não altera os helpers atuais parse_valor/parse_data nem o modelo",
            "Converte a data para AAAA-MM-DD e garante valor positivo",
        ]
        * 40
    )
    assert "a cycle of 3 sentence patterns" in repetition("Let me write the cards.\n" + cycle)
    # the false positive of the calibration run: a converging plan that deliberated, re-writing
    # the same code snippet a few times between varied ideas, compressed 17x and was cut
    snippet = (
        "```python\n@app.command(context_settings={'ignore_unknown_options': True})\n"
        "def converter(valor: str, unidade: str) -> None:\n    ...\n```\n"
    )
    ideas = [
        "OK, executive decision: I'll treat this as a risk and let the Worker verify it early.",
        "But better: design it so it works regardless of how the parser splits the tokens.",
        "Idea: use a custom parser on the argument? No, that does not change tokenization.",
        "Idea: the context has allow_interspersed_args, but that is about order, not dashes.",
        "Idea: an app-level setting on the Typer object; I do not think there is a relevant one.",
        "Hmm, actually, the safest route is a test that calls the command with -40 exactly.",
        "If that test fails, the Worker adds ignore_unknown_options and checks again.",
        "The spec asks for one decimal place, so the format string is the easy part here.",
        "Rounding 37.77 gives 37.8 with the default formatting, which matches criterion four.",
        "What about lowercase units? Normalising with upper() covers criterion seven.",
        "An invalid unit must exit with a non-zero code and print nothing converted.",
        "A non-numeric value fails the float conversion; catching it gives a clear message.",
        "Without arguments, Click's missing-argument error already exits with code two.",
        "So the plan has three tasks: the pure functions, the command, and the error paths.",
    ]
    deliberation = (
        "".join(idea + "\n" + (snippet if i % 4 == 0 else "") for i, idea in enumerate(ideas)) * 6
    )  # the same thoughts revisited a few times, as a long deliberation does
    assert repetition(deliberation) == ""


@respx.mock
async def test_a_streamed_answer_that_loops_is_cut_and_still_metered(provider):
    from loompa.llm.providers import LoopDetected

    chunks = [delta(reasoning=line + "\n") for line in LOOP.strip().splitlines() if line]
    respx.post(URL).mock(return_value=httpx.Response(200, headers=SSE, content=sse(*chunks)))
    with pytest.raises(LoopDetected) as exc:
        await provider.complete("m", [Message("user", "julgue a entrega")])
    partial = exc.value.partial
    assert partial.finish_reason == "loop" and partial.output_tokens > 1000
    assert partial.input_tokens > 0 and "sentence pattern" in exc.value.sample
    assert not exc.value.retryable
    await provider.aclose()


async def test_the_router_traces_a_loop_and_tries_the_next_model(tmp_path):
    from loompa.config.schema import ModelCandidate
    from loompa.finance import CostTracker
    from loompa.llm import MockProvider
    from loompa.llm.providers import LLMResponse, LoopDetected
    from loompa.store import Store
    from loompa.trace import Tracer, read_trace

    cfg = default_config()
    cfg.models.tiers = {
        "tier2": [
            ModelCandidate(provider="a", model="looper"),
            ModelCandidate(provider="b", model="ok"),
        ]
    }
    cfg.models.matrix = {}

    class Looper(MockProvider):
        async def complete(self, model, messages, **kw):  # type: ignore[override]
            partial = LLMResponse("", [], model, "a", 900, 30000, finish_reason="loop")
            partial.raw = {"choices": [{"message": {"reasoning": LOOP}}]}
            raise LoopDetected(
                "a/looper: raciocínio em loop, cortado (x)", partial=partial, sample="x"
            )

    events: list[tuple[str, dict]] = []
    store = Store(":memory:")
    router = ModelRouter(
        cfg,
        tracker=CostTracker(store, cfg, "f"),
        providers={"a": Looper("a"), "b": MockProvider("b", script=lambda *a: "veredito")},
        tracer=Tracer(tmp_path),
        on_event=lambda t, **kw: events.append((t, kw)),
    )
    rc = await router.complete("inspector", [Message("user", "u")], story_id="S-1")
    assert rc.response.text == "veredito" and rc.candidate.model == "ok"
    assert [t for t, _ in events] == ["llm.loop", "llm.fallthrough"]  # one loop rests nothing
    assert events[1][1]["reason"] == "loop"
    (span,) = [s for s in read_trace(tmp_path / "S-1.jsonl").spans if s.get("kind") == "llm"]
    first = span["attrs"]["attempts"][0]
    assert first["outcome"] == "loop" and first["output_tokens"] == 30000
    assert "doesn't use" in first["reasoning_tail"]
    assert store.usage_totals("f")["calls"] == 2  # the cut attempt was metered too


def test_ops_tells_the_founder_a_loop_plainly_and_tries_again_at_once():
    from loompa.agents.ops import triage
    from loompa.comms import audit_executive_text

    t = triage(LLMError("todos os modelos do tier falharam: a/x: raciocínio em loop, cortado (y)"))
    assert not t.transient and "repetitivo" in t.cause and audit_executive_text(t.cause) == []


def _calls(n: int, args: str = '{"path": "a.py"}', distinct: bool = False) -> list[dict]:
    return [
        delta(
            tool_calls=[
                {
                    "index": i,
                    "id": f"call_{i}",
                    "type": "function",
                    "function": {
                        "name": "read_file",
                        "arguments": f'{{"path": "f{i}.py"}}' if distinct else args,
                    },
                }
            ]
        )
        for i in range(n)
    ]


def test_a_storm_of_tool_calls_is_told_apart_from_a_step_that_reads_a_few_files():
    """ADR-0036 §2: real answers asked for fewer than 20 calls; the storms for thousands."""
    from loompa.llm.providers import STORM_CALLS, STORM_REPEATS

    few = _StreamedAnswer()
    for c in _calls(6, distinct=True):
        few.feed("data: " + json.dumps(c))
    assert few.storm() == ""
    same = _StreamedAnswer()
    for c in _calls(STORM_REPEATS + 1):
        same.feed("data: " + json.dumps(c))
    assert "the same tool call" in same.storm()
    many = _StreamedAnswer()
    for c in _calls(STORM_CALLS + 2, distinct=True):
        many.feed("data: " + json.dumps(c))
    assert "tool calls in one answer" in many.storm()


@respx.mock
async def test_a_storm_is_cut_in_the_stream_and_says_who_wrote_it(provider):
    from loompa.llm.providers import LoopDetected

    body = sse({**delta(content=""), "provider": "Makora"}, *_calls(30), "data: [DONE]")
    respx.post(URL).mock(return_value=httpx.Response(200, headers=SSE, content=body))
    with pytest.raises(LoopDetected) as err:
        await provider.complete("xiaomi/mimo-v2.6-flash", [Message("user", "u")])
    assert err.value.storm and err.value.partial.served_by == "Makora"
    assert err.value.partial.finish_reason == "storm"


@respx.mock
async def test_the_founders_ignored_upstreams_go_in_every_openrouter_call(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "k")
    cfg = default_config().providers["openrouter"]
    cfg.ignore_upstreams = ["makora"]
    route = respx.post(URL).mock(return_value=httpx.Response(200, headers=SSE, content=ANSWER))
    p = OpenAICompatibleProvider("openrouter", cfg)
    await p.complete("m", [Message("user", "u")], ignore_upstreams=["io-net"])
    assert json.loads(route.calls[0].request.content)["provider"] == {
        "ignore": ["io-net", "makora"]
    }
    await p.aclose()


@respx.mock
async def test_the_founders_upstream_sort_goes_in_every_openrouter_call(monkeypatch, tmp_path):
    from loompa.config.settings import ProviderPatch, SettingsPatch, apply_settings

    monkeypatch.setenv("OPENROUTER_API_KEY", "k")
    config = default_config()
    route = respx.post(URL).mock(return_value=httpx.Response(200, headers=SSE, content=ANSWER))
    p = OpenAICompatibleProvider("openrouter", config.providers["openrouter"])
    await p.complete("m", [Message("user", "u")])
    assert "provider" not in json.loads(route.calls[0].request.content)  # OpenRouter's default
    notes = apply_settings(
        tmp_path,
        config,
        SettingsPatch(providers={"openrouter": ProviderPatch(upstream_sort="throughput")}),
    )
    assert notes == ["openrouter: fornecedor escolhido por velocidade"]
    # the settings screen shows it, for the founder's "Rota da OpenRouter" choice
    from loompa.config.secrets import Secrets
    from loompa.config.settings import describe_settings

    shown = {p["name"]: p for p in describe_settings(config, Secrets({}))["providers"]}
    assert shown["openrouter"]["upstream_sort"] == "throughput"
    assert shown["openrouter"]["routes_upstreams"] is True
    p = OpenAICompatibleProvider("openrouter", config.providers["openrouter"])
    await p.complete("m", [Message("user", "u")], ignore_upstreams=["io-net"])
    # a preference, not `sort`: sorting switches off the routing that keeps the cache (SP-039)
    assert json.loads(route.calls[1].request.content)["provider"] == {
        "ignore": ["io-net"],
        "preferred_min_throughput": {"p50": 40},
    }
    await p.aclose()
    # and a permanent list, given as OpenRouter names them
    notes = apply_settings(
        tmp_path,
        config,
        SettingsPatch(
            providers={"openrouter": ProviderPatch(ignore_upstreams=["Novita", "Io Net"])}
        ),
    )
    assert config.providers["openrouter"].ignore_upstreams == ["io-net", "novita"]
    assert notes == ["openrouter: fornecedores deixados de fora: io-net, novita"]


@respx.mock
async def test_claude_through_openrouter_asks_for_the_prompt_cache(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "k")
    cfg = default_config().providers["openrouter"]
    route = respx.post(URL).mock(return_value=httpx.Response(200, headers=SSE, content=ANSWER))
    p = OpenAICompatibleProvider("openrouter", cfg)
    await p.complete("anthropic/claude-haiku-5.5", [Message("user", "u")])
    await p.complete("xiaomi/mimo-v2.6-flash", [Message("user", "u")])
    first, second = (json.loads(c.request.content) for c in route.calls)
    assert first["cache_control"] == {"type": "ephemeral"}
    assert "cache_control" not in second
    await p.aclose()


@respx.mock
async def test_the_call_in_flight_is_told_live_from_start_to_end(monkeypatch):
    """Founder, 27/10: the card's tokens climb while the model writes. The router tells the
    panel the call's start (model, tier, effort), its tokens every LIVE_EVERY_S and its end."""
    from loompa.llm import router as router_mod

    monkeypatch.setenv("OPENROUTER_API_KEY", "k")
    monkeypatch.setattr(router_mod, "LIVE_EVERY_S", 0.0)

    async def slow() -> AsyncIterator[bytes]:
        for word in ("um ", "dois ", "três"):
            await asyncio.sleep(0.02)
            yield sse(delta(content=word))
        yield sse(
            {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": {}},
            "data: [DONE]",
        )

    respx.post(URL).mock(return_value=httpx.Response(200, headers=SSE, content=slow()))
    live: list[tuple[str, dict]] = []
    router = ModelRouter(default_config())
    router.on_live = lambda phase, **kw: live.append((phase, kw))
    rc = await router.complete("worker", [Message("user", "u")], story_id="S-1", agent="Worker Loompa")
    phases = [p for p, _ in live]
    assert phases[0] == "start" and phases[-1] == "end" and "tokens" in phases
    assert live[0][1]["tier"] == rc.tier and live[0][1]["agent"] == "Worker Loompa"
    assert max(kw.get("tokens", 0) for _, kw in live) == len("um dois três") // 4
    await router.aclose()


async def test_the_live_call_is_kept_for_the_panel_and_never_stored(factory):  # noqa: F811
    from test_engine import make_ctx

    ctx = make_ctx(factory, dry_run=True)
    before = len(ctx.store.events_between(ctx.slug, "2000-01-01", "2999-01-01"))
    heard: list[dict] = []
    ctx.listeners.append(heard.append)
    ctx._on_live("start", story_id="S-1", agent="Worker Loompa", model="openrouter/a/b", tier="tier2", effort="high")
    ctx._on_live("tokens", story_id="S-1", agent="Worker Loompa", model="openrouter/a/b", tier="tier2", effort="high", tokens=640)
    assert ctx.live_calls["S-1"]["tokens"] == 640 and ctx.live_calls["S-1"]["effort"] == "high"
    ctx._on_live("end", story_id="S-1", agent="Worker Loompa")
    assert "S-1" not in ctx.live_calls
    assert [e["payload"]["phase"] for e in heard] == ["start", "tokens", "end"]
    assert all(e["id"] is None and e["type"] == "llm.live" for e in heard)  # no store row
    assert len(ctx.store.events_between(ctx.slug, "2000-01-01", "2999-01-01")) == before
    await ctx.aclose()


def test_the_live_line_says_what_the_model_is_writing_now():
    """Founder, 27/10: "pensando" while it reasons, "respondendo" for the answer, and the tool
    and file while it writes a tool call; the backstage shows the tail of that stream."""
    a = _StreamedAnswer()
    a.feed("data: " + json.dumps(delta(reasoning="Let me check the album module first.")))
    assert a.now()["mode"] == "thinking" and "album module" in a.now()["tail"]
    a.feed("data: " + json.dumps(delta(tool_calls=[{"index": 0, "function": {"name": "edit_file", "arguments": '{"path": "src/escolha_ovo.js", "old'}}])))
    now = a.now()
    assert (now["mode"], now["tool"], now["path"]) == ("tool", "edit_file", "src/escolha_ovo.js")
    a.feed("data: " + json.dumps(delta(content="Pronto.")))
    assert a.now()["mode"] == "answering"


async def test_a_running_tool_is_told_live_and_never_stored(factory):  # noqa: F811
    from test_engine import make_ctx

    ctx = make_ctx(factory, dry_run=True)
    before = len(ctx.store.events_between(ctx.slug, "2000-01-01", "2999-01-01"))
    heard: list[dict] = []
    ctx.listeners.append(heard.append)
    ctx.tool_live("start", story_id="S-1", agent="Worker Loompa", tool="run_tests")
    assert ctx.live_tools["S-1"]["tool"] == "run_tests"
    ctx.tool_live("end", story_id="S-1", agent="Worker Loompa", tool="run_tests")
    assert "S-1" not in ctx.live_tools and [e["type"] for e in heard] == ["tool.live", "tool.live"]
    assert len(ctx.store.events_between(ctx.slug, "2000-01-01", "2999-01-01")) == before
    await ctx.aclose()


def test_the_panel_gets_only_what_is_new_and_can_rebuild_the_whole_stream():
    """Founder, 27/10: the backstage scrolls back to the start of the thinking, not only its tail."""
    a = _StreamedAnswer()
    a.feed("data: " + json.dumps(delta(reasoning="Primeiro ")))
    a.feed("data: " + json.dumps(delta(reasoning="eu leio.")))
    assert a.news() == [["thinking", "Primeiro eu leio."]]
    a.feed("data: " + json.dumps(delta(reasoning=" Depois edito.")))
    a.feed("data: " + json.dumps(delta(tool_calls=[{"index": 0, "function": {"name": "edit_file", "arguments": '{"path"'}}])))
    a.feed("data: " + json.dumps(delta(tool_calls=[{"index": 0, "function": {"arguments": ': "a.js"}'}}])))
    assert a.news() == [["thinking", " Depois edito."], ["tool:edit_file", '{"path": "a.js"}']]
    assert a.news() == []
    assert "".join(t for _, t in a.log) == 'Primeiro eu leio. Depois edito.{"path": "a.js"}'


async def test_a_command_tells_its_output_as_it_runs(tmp_path):
    """Founder, 27/10: the backstage shows the terminal of the tests while they run."""
    from loompa.aci.runner import run_command

    heard: list[str] = []
    res = await run_command("python3 -c \"print('um'); print('dois')\"", tmp_path, on_output=heard.append)
    assert "um" in "".join(heard) and "dois" in "".join(heard) and "dois" in res.stdout


@respx.mock
async def test_each_rounds_thinking_is_kept_in_the_trace(tmp_path, monkeypatch):
    """Founder, 27/10: a past round's thinking could not be read again; only its answer was kept."""
    from loompa import trace_view
    from loompa.trace import Tracer

    monkeypatch.setenv("OPENROUTER_API_KEY", "k")

    async def stream() -> AsyncIterator[bytes]:
        yield sse(delta(reasoning="Primeiro eu leio o arquivo, depois edito."))
        yield sse(delta(content="ok"))
        yield sse({"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": {}}, "data: [DONE]")

    respx.post(URL).mock(return_value=httpx.Response(200, headers=SSE, content=stream()))
    traces = tmp_path / ".loompa" / "traces"
    router = ModelRouter(default_config(), tracer=Tracer(traces))
    rc = await router.complete("worker", [Message("user", "u")], story_id="S-1", agent="Worker Loompa")
    d = trace_view.detail(tmp_path, "S-1", rc.span_id)
    assert d["thought"]["content"] == "Primeiro eu leio o arquivo, depois edito."
    await router.aclose()
