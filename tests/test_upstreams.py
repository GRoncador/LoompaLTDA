"""Which of a model's OpenRouter upstreams a call goes to: price in a loop and cache hits measured
call by call (cost analysis of November, C1)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from loompa.config import default_config
from loompa.config.schema import ALL_CLUSTERS, ModelCandidate
from loompa.llm import Message, ModelRouter
from loompa.llm.providers import LLMResponse, MockProvider, llm_session
from loompa.llm.upstreams import (
    MAX_GAP_S,
    MIN_CALLS,
    CacheBoard,
    cache_loss,
    effective_price,
    price_outliers,
    reusable_tokens,
    wilson_low,
)


def _endpoint(name: str, prompt: str, cache: str | None, tools: bool = True) -> dict[str, Any]:
    pricing = {"prompt": prompt, "completion": "0.00000028"}
    if cache is not None:
        pricing["input_cache_read"] = cache
    return {
        "provider_name": name,
        "pricing": pricing,
        "supported_parameters": ["tools"] if tools else [],
    }


# MiMo Flash on 04/11, as OpenRouter published it
FLASH = {
    "data": {
        "endpoints": [
            _endpoint("Darkbloom", "0.0000001", "0.00000005"),
            _endpoint("DeepInfra", "0.00000014", "0.0000000028"),
            _endpoint("Cohere", "0.00000014", "0.000000003"),
            _endpoint("Venice", "0.000000175", "0.00000000375"),
            _endpoint("NoTools", "0.00000001", None, tools=False),
        ]
    }
}


def test_an_upstream_whose_cache_read_is_dear_is_dear_in_a_loop():
    """Darkbloom's input is the cheapest of the list and its cache read 50% of it: in a loop
    that reads 95% of its prompt from the cache it costs several times DeepInfra."""
    dark = effective_price(FLASH["data"]["endpoints"][0]["pricing"])
    deep = effective_price(FLASH["data"]["endpoints"][1]["pricing"])
    assert dark and deep and dark > 2.5 * deep  # ~3x with the output a loop writes
    assert price_outliers(FLASH) == {"darkbloom": pytest.approx(dark / deep, rel=0.02)}
    # an upstream with no cache-read price is read as one without a cache
    nocache = {
        "data": {
            "endpoints": [*FLASH["data"]["endpoints"][1:3], _endpoint("Plain", "0.00000014", None)]
        }
    }
    assert "plain" in price_outliers(nocache)
    # never every one of them
    alone = {"data": {"endpoints": [FLASH["data"]["endpoints"][0]]}}
    assert price_outliers(alone) == {}


def test_the_board_condemns_an_upstream_only_on_many_calls_and_several_loops():
    board = CacheBoard()
    for i in range(MIN_CALLS):
        board.record("m", "cohere", "loop-1", missed=i % 3 == 0)
    assert not board.bad("m", "cohere")  # every miss on one loop
    for i in range(MIN_CALLS):
        board.record("m", "cohere", f"loop-{i % 4}", missed=i % 3 == 0)
    assert board.bad("m", "cohere")
    for i in range(60):
        board.record("m", "deepinfra", f"loop-{i % 6}", missed=i == 0)
    assert not board.bad("m", "deepinfra")  # about 1% of misses
    assert wilson_low(0, 10) == 0.0 and 0.0 < wilson_low(7, 20) < 0.35


def test_a_loss_every_upstream_shows_condemns_none_of_them():
    """C1 calibration (08/11): with the share lost measured on every call, a loss the model shows
    on every upstream is not one upstream's fault; an upstream is left out only when it loses
    clearly more than its best measured peer, or when it has no measured peer."""
    board = CacheBoard()
    for i in range(MIN_CALLS * 2):
        board.record("m", "gmicloud", f"loop-{i % 4}", loss=0.37)
        board.record("m", "novita", f"loop-{i % 4}", loss=0.33)
    assert not board.bad("m", "gmicloud") and not board.bad("m", "novita")
    for i in range(MIN_CALLS * 2):
        board.record("m", "novita", f"loop-{i % 4}", loss=0.02)  # novita now keeps its cache
    assert board.bad("m", "gmicloud") and not board.bad("m", "novita")
    alone = CacheBoard()
    for i in range(MIN_CALLS):
        alone.record("m", "gmicloud", f"loop-{i % 4}", loss=0.37)
    assert alone.bad("m", "gmicloud")  # no peer measured: the absolute bar decides


def test_what_the_previous_call_already_sent_is_the_reusable_part():
    before = [(1, 100), (2, 300)]
    assert reusable_tokens(before, [(1, 100), (2, 300), (3, 600)], 10_000) == 4_000
    assert reusable_tokens(before, [(9, 100), (2, 300), (3, 600)], 10_000) == 0  # rewritten head


class _Upstream(MockProvider):
    """OpenRouter as the router sees it: served by `upstream`, reading back `cached` tokens."""

    routes_upstreams = True

    def __init__(self) -> None:
        super().__init__("openrouter", script=lambda *a: "ok")
        self.upstream = "Cohere"
        self.cached = 0
        self.ignored: list[list[str]] = []

    async def endpoints(self, model: str) -> Any:
        return FLASH

    async def complete(self, model, messages, **kw):  # type: ignore[override]
        self.ignored.append(list(kw.get("ignore_upstreams") or []))
        return LLMResponse(
            "ok",
            [],
            model,
            "openrouter",
            20_000,
            10,
            cached_tokens=self.cached,
            served_by=self.upstream,
        )


def _router(prov: _Upstream, events: list | None = None) -> ModelRouter:
    cfg = default_config()
    tier = [ModelCandidate(provider="openrouter", model="xiaomi/mimo-v2.6-flash")]
    cfg.models.tiers = {"tier1": tier, "tier2": tier, "tier3": tier}
    cfg.models.matrix = {
        c: {t: list(tier) for t in ("tier1", "tier2", "tier3")} for c in ALL_CLUSTERS
    }
    return ModelRouter(
        cfg,
        providers={"openrouter": prov},
        on_event=(lambda t, **kw: events.append((t, kw))) if events is not None else None,
    )


async def test_an_upstream_that_loses_the_cache_is_left_out_of_that_model_from_the_next_call():
    """SP-039: all of MiMo Flash went to Cohere, which read back nothing on a fifth of the calls
    every day while DeepInfra, for the same model, kept ~99%."""
    prov = _Upstream()
    events: list[tuple[str, dict]] = []
    router = _router(prov, events)
    router.cache_board = CacheBoard()  # this test's own board
    history = [Message("system", "s" * 4000), Message("user", "u" * 4000)]
    for n in range(MIN_CALLS * 2):
        with llm_session(f"loop-{n // 8}"):
            history.append(Message("assistant", f"step {n}"))
            await router.complete("worker", list(history))
        if any(t == "llm.upstream_avoided" for t, _ in events):
            break
    (avoided,) = [kw for t, kw in events if t == "llm.upstream_avoided"]
    assert avoided["upstream"] == "cohere" and avoided["reason"] == "cache"
    assert avoided["rest_s"] == 3 * 86400  # three days, then measured again
    await router.complete("worker", [Message("user", "next")])
    assert "cohere" in prov.ignored[-1] and "darkbloom" in prov.ignored[-1]  # and the dear one


async def test_an_upstream_that_keeps_the_cache_is_never_left_out():
    prov = _Upstream()
    prov.upstream, prov.cached = "DeepInfra", 19_000
    events: list[tuple[str, dict]] = []
    router = _router(prov, events)
    router.cache_board = CacheBoard()
    history = [Message("system", "s" * 4000), Message("user", "u" * 4000)]
    for n in range(MIN_CALLS * 2):
        with llm_session(f"loop-{n // 8}"):
            history.append(Message("assistant", f"step {n}"))
            await router.complete("worker", list(history))
    assert not [t for t, _ in events if t == "llm.upstream_avoided"]
    assert prov.ignored[-1] == ["darkbloom"]  # only the one too dear in a loop


async def test_an_upstream_with_chronic_partial_cache_loss_is_excluded():
    """C1 partial loss: GMICloud on MiMo Pro returned ~65% of cache (over the 50% half-rule),
    losing 35% of prompt cache on every call. Continuous loss measurement detects and excludes it."""
    prov = _Upstream()
    prov.upstream, prov.cached = (
        "GMICloud",
        5_000,
    )  # out of ~8,000 reusable tokens (> 50%, but ~37% loss)
    events: list[tuple[str, dict]] = []
    router = _router(prov, events)
    router.cache_board = CacheBoard()
    history = [Message("system", "s" * 4000), Message("user", "u" * 4000)]
    for n in range(MIN_CALLS * 2):
        with llm_session(f"loop-{n // 8}"):
            history.append(Message("assistant", f"step {n}"))
            await router.complete("worker", list(history))
        if any(t == "llm.upstream_avoided" for t, _ in events):
            break
    (avoided,) = [kw for t, kw in events if t == "llm.upstream_avoided"]
    assert avoided["upstream"] == "gmicloud" and avoided["reason"] == "cache"


async def test_one_session_over_many_loops_counts_its_loops_and_its_own_system_blocks():
    """C2 made the session one per story and agent: the Architect's plan, Pre-flight and diagnosis
    open their loops with their own system blocks in one session, and "misses on 3 loops" would
    have needed 3 stories (verification of 04/11)."""
    prov = _Upstream()
    events: list[tuple[str, dict]] = []
    router = _router(prov, events)
    router.cache_board = CacheBoard()
    for n in range(MIN_CALLS * 2):
        if n % 8 == 0:
            history = [
                Message("system", f"role {n // 8} " + "s" * 4000),
                Message("user", "u" * 4000),
            ]
        with llm_session("SF-1:Architect Loompa", loop=f"loop-{n // 8}"):
            history.append(Message("assistant", f"step {n}"))
            await router.complete("worker", list(history))
        if any(t == "llm.upstream_avoided" for t, _ in events):
            break
    assert [kw for t, kw in events if t == "llm.upstream_avoided"]  # three loops, one session
    assert not [t for t, _ in events if t == "llm.system_changed"]  # a new loop, its own block
    with llm_session("SF-1:Architect Loompa", loop="loop-x"):
        await router.complete("worker", [Message("system", "a"), Message("user", "u")])
        await router.complete("worker", [Message("system", "b"), Message("user", "u")])
    assert [t for t, _ in events if t == "llm.system_changed"] == ["llm.system_changed"]


def test_a_cache_exclusion_survives_a_restart_for_its_own_days_and_model():
    router = _router(_Upstream())
    now = datetime.now(UTC)
    router.remember_rested(
        [
            {
                "type": "llm.upstream_avoided",
                "created_at": (now - timedelta(days=1)).isoformat(),
                "payload": {
                    "provider": "openrouter",
                    "upstream": "cohere",
                    "reason": "cache",
                    "for_model": "xiaomi/mimo-v2.6-flash",
                    "rest_s": 3 * 86400,
                    "falls": 1,
                },
            },
            {  # a storm: every model, six hours
                "type": "llm.upstream_avoided",
                "created_at": (now - timedelta(hours=1)).isoformat(),
                "payload": {"provider": "openrouter", "upstream": "io-net"},
            },
        ],
        now.isoformat(),
    )
    assert router._skipped_upstreams("openrouter", "xiaomi/mimo-v2.6-flash") == ["cohere", "io-net"]
    assert router._skipped_upstreams("openrouter", "xiaomi/mimo-v2.6-pro") == ["io-net"]


def test_the_cost_report_measures_what_the_analysis_set_as_goals():
    """Cost analysis of November, section 6: each sprint shows whether the fixes moved them."""
    from loompa.finance.cost_report import indicators

    def row(model: str, cost: float, ms: int = 1000, served: str = "Cohere") -> dict[str, Any]:
        return {
            "role": "worker",
            "tier": "tier2",
            "model": model,
            "cost_usd": cost,
            "duration_ms": ms,
            "input_tokens": 1000,
            "cached_tokens": 600,
            "served_by": served,
        }

    rows = [row("mimo", 0.01) for _ in range(9)] + [row("haiku", 0.10, ms=300_000, served="AWS")]
    events = [
        {"type": "story.stage", "story_id": "SF-1", "payload": {"stage": "DONE"}},
        {
            "type": "worker.dod_incomplete",
            "story_id": "SF-1",
            "payload": {"missing": ["Traceability: the plan proves criterion 1 …"]},
        },
        {"type": "gate.outcome", "story_id": "SF-1", "payload": {"rule": "closed_set"}},
        {"type": "story.blocked", "story_id": "SF-1", "payload": {"reason": "design"}},
    ]
    got = indicators(rows, events)
    assert got["deliveries"] == 1 and got["reserve_share"] == pytest.approx(0.10 / 0.19, rel=0.01)
    assert got["slow_time_share"] == pytest.approx(300_000 / 309_000, rel=0.01)
    assert got["traceability_returns_per_delivery"] == 1.0
    assert got["closed_list_fixes_per_delivery"] == 1.0 and got["stops_per_delivery"] == 0.0
    assert got["cache_by_upstream"][0]["cache_hit"] == 0.6


def test_each_full_price_prompt_token_has_one_cause():
    """Cost analysis of November, 2.6 and C0: 30 points of the spend the upstream's, 9 the
    factory's compaction, 6 a cache that expired; each sprint must show them apart."""
    last = ("flash", "cohere", 40_000, 100.0, "loop-1")
    assert cache_loss(None, ("flash", "cohere", 40_000, 101.0, "loop-1"), 0, 0) == {"first": 0}
    assert cache_loss(last, ("flash", "cohere", 42_000, 101.0, "loop-2"), 5_000, 5_000) == {
        "first": 0
    }
    assert cache_loss(last, ("flash", "deepinfra", 42_000, 101.0, "loop-1"), 40_000, 0) == {
        "switched": 40_000
    }
    late = 100.0 + MAX_GAP_S + 1
    assert cache_loss(last, ("flash", "cohere", 42_000, late, "loop-1"), 40_000, 0) == {
        "expired": 40_000
    }
    # the upstream read back 10k of an identical 40k prefix: its loss
    assert cache_loss(last, ("flash", "cohere", 42_000, 101.0, "loop-1"), 40_000, 10_000) == {
        "upstream": 30_000
    }
    # the history was rewritten 25k tokens in: the 15k after it are ours, the upstream kept all
    assert cache_loss(last, ("flash", "cohere", 42_000, 101.0, "loop-1"), 25_000, 25_000) == {
        "rewritten": 15_000
    }
    # rewritten 38k in and nothing read back (OpenCode's MiMo, 08/11): all of it is ours
    assert cache_loss(last, ("flash", "cohere", 42_000, 101.0, "loop-1"), 38_000, 0) == {
        "rewritten": 40_000
    }
    # three short results rewritten near the end (2k tokens, under the rounding share), nothing
    # read back: the messages say it was a rewrite, so the whole loss is ours
    assert cache_loss(
        last, ("flash", "cohere", 42_000, 101.0, "loop-1"), 39_500, 0, extended=False
    ) == {"rewritten": 39_500}
    assert cache_loss(
        last, ("flash", "cohere", 42_000, 101.0, "loop-1"), 40_000, 10_000, extended=True
    ) == {"upstream": 30_000}


async def test_each_call_records_what_it_paid_for_lost_cache_at_its_upstreams_price(tmp_path):
    from loompa.finance.tracker import CostTracker
    from loompa.store import Store

    store = Store(tmp_path / "state.db")
    prov = _Upstream()
    router = _router(prov)
    router.tracker = CostTracker(store, router.config, "f")
    router.cache_board = CacheBoard()
    history = [Message("system", "s" * 4000), Message("user", "u" * 4000)]
    with llm_session("SF-1:Worker Loompa", loop="loop-1"):
        await router.complete("worker", list(history))
        history.append(Message("assistant", "step"))
        await router.complete("worker", list(history))
    first, second = store.usage_window("f", "2000-01-01", "2100-01-01")
    assert json.loads(first["cache_loss"]) == {"first": 0.0}
    lost = json.loads(second["cache_loss"])
    # Cohere read back nothing of a prefix of about 20k tokens, at US$ 0.14/M - 0.003/M
    assert set(lost) == {"upstream", "board"}  # the board's mark goes with it (a restart)
    assert lost["board"] == [1, "loop-1"]
    assert lost["upstream"] == pytest.approx(20_000 * (0.00000014 - 0.000000003), rel=0.01)
    from loompa.finance.cost_report import cache_losses

    got = cache_losses([first, second], spend=1.0)
    assert got["upstream"] == pytest.approx(lost["upstream"], abs=1e-4)
    assert got["first_call_cache"] == 0.0 and got["measured_calls"] == 2


async def test_a_plan_that_serves_the_model_itself_has_its_lost_cache_measured(tmp_path):
    """Tamagotchi SP-041/042 (08/11): the cache was measured on OpenRouter's calls only, so
    `loompa costs` showed 2% lost to rewrites while OpenCode Go's plan lost 54% of its allowance
    there. A provider with no upstreams gets the loss measured, never the upstream board."""
    from loompa.finance.tracker import CostTracker
    from loompa.store import Store

    store = Store(tmp_path / "state.db")
    prov = _Upstream()
    prov.routes_upstreams = False  # type: ignore[misc]
    prov.upstream = ""
    router = _router(prov)
    router.tracker = CostTracker(store, router.config, "f")
    router.cache_board = CacheBoard()
    history = [Message("system", "s" * 4000), Message("user", "u" * 4000)]
    with llm_session("SF-1:Worker Loompa", loop="loop-1"):
        history += [Message("assistant", "step"), Message("tool", "x" * 2000)]
        await router.complete("worker", list(history))
        history[-1] = Message("tool", "[pruned] earlier result")  # the compaction rewrote it
        history.append(Message("assistant", "next"))
        await router.complete("worker", list(history))
    first, second = store.usage_window("f", "2000-01-01", "2100-01-01")
    assert json.loads(first["cache_loss"]) == {"first": 0.0}
    lost = json.loads(second["cache_loss"])
    assert set(lost) == {"rewritten"} and lost["rewritten"] > 0  # ours, and no board mark
    assert not router.cache_board._records


def test_a_plans_calls_count_at_list_price_in_the_indicators():
    from loompa.finance.cost_report import indicators

    rows = [
        {"model": "mimo-v2.6-flash", "provider": "opencode_go", "served_by": "", "role": "worker",
         "tier": "tier2", "cost_usd": 0.0, "list_cost_usd": 1.0, "cost_source": "subscription",
         "input_tokens": 100_000, "cached_tokens": 0, "duration_ms": 1000,
         "cache_loss": json.dumps({"rewritten": 0.5})},
        {"model": "xiaomi/mimo-v2.6-flash", "provider": "openrouter", "served_by": "DeepInfra",
         "role": "worker", "tier": "tier2", "cost_usd": 1.0, "cost_source": "provider",
         "input_tokens": 100_000, "cached_tokens": 90_000, "duration_ms": 1000, "cache_loss": ""},
    ]  # fmt: skip
    got = indicators(rows, [])
    assert got["cache_lost"]["rewritten"] == 0.25  # half of the plan's US$ 1 of a US$ 2 window
    assert {c["upstream"] for c in got["cache_by_upstream"]} == {"opencode_go", "DeepInfra"}


def test_the_cost_report_tells_tries_first_pass_and_looking_rounds():
    """Cost analysis of November, section 6: first pass 20% of the spend, retries 22%, 10.3 task
    runs per delivery, 55% of the Worker's spend in rounds that only looked."""
    from loompa.finance.cost_report import exploration, first_pass, task_tries

    def task(n: int, label: str, cost: float, ended: str = "done") -> dict[str, Any]:
        return {
            "type": "worker.task",
            "story_id": "SF-1",
            "payload": {"task": n, "label": label, "cost_usd": cost, "ended_by": ended},
        }

    events = [
        task(1, "main", 0.10),  # done on its first try
        task(2, "main", 0.20, "loop"),
        task(2, "self_check", 0.05, "loop"),
        task(2, "main", 0.30),  # its second try
    ]
    tries = task_tries(events, spend=1.0)
    assert tries["runs"] == 3 and tries["retries"] == 0.3
    assert tries["first_try_done"] == pytest.approx(0.10)
    stages = [
        {
            "type": "story.stage",
            "story_id": "SF-1",
            "created_at": "t1",
            "payload": {"node": "node_spec"},
        },
        {
            "type": "story.stage",
            "story_id": "SF-1",
            "created_at": "t3",
            "payload": {"node": "node_spec"},
        },
    ]
    rows = [
        {"story_id": "SF-1", "agent": "Analyst Loompa", "created_at": "t2", "cost_usd": 0.2},
        {"story_id": "SF-1", "agent": "Analyst Loompa", "created_at": "t4", "cost_usd": 0.2},
    ]
    assert first_pass(rows, stages, tries["first_try_done"], spend=1.0) == pytest.approx(0.3)
    calls = [
        {
            "type": "llm.call",
            "story_id": "SF-1",
            "agent": "Worker Loompa",
            "payload": {"role": "worker", "cost_usd": 0.3},
        },
        {
            "type": "tool.call",
            "story_id": "SF-1",
            "agent": "Worker Loompa",
            "payload": {"tool": "read_file"},
        },
        {
            "type": "llm.call",
            "story_id": "SF-1",
            "agent": "Worker Loompa",
            "payload": {"role": "worker", "cost_usd": 0.1},
        },
        {
            "type": "tool.call",
            "story_id": "SF-1",
            "agent": "Worker Loompa",
            "payload": {"tool": "edit_file"},
        },
    ]
    assert exploration(calls) == pytest.approx(0.75)


def test_an_answer_in_characters_the_talk_never_used_is_garbage():
    """SP-040: MiMo Flash on one upstream answered the UX with soups of Chinese commas and
    ideographs, three times; 6,980 sound answers of tamagotchi's traces score under 2%."""
    from loompa.llm.providers import garbled

    talk = [Message("system", "Respond with JSON only."), Message("user", "Desenhe a festa: ação")]
    soup = (
        '2:是是义不存在，指是一通常字不存在义然：（不代表：：不存在：：：到到::::: to! @:异": 这是一个致 '
        * 3
    )
    assert garbled(soup, talk)
    assert not garbled('{"screens": [{"id": "festa", "title": "Festa de adoção"}]}' * 5, talk)
    # pixel art is dots and hashes, all in the talk's own characters
    assert not garbled(
        "Row 11: '........##############........' = 30 ✓\n" * 6, talk + [Message("user", "✓")]
    )
    # a talk in Chinese answers in Chinese
    zh = [Message("user", "请用中文回答，说明这个问题。")]
    assert not garbled("这是一个关于界面的说明，包含按钮和文字。" * 12, zh)


async def test_a_garbled_answer_is_asked_again_with_its_upstream_left_out():
    prov = _Upstream()
    prov.upstream = "DeepInfra"
    answers = iter(
        ["义不存在，指是一通常字不存在义然：（不代表：：不存在：：：到到" * 8, '{"ok": true}']
    )

    async def complete(model, messages, **kw):  # type: ignore[no-untyped-def]
        prov.ignored.append(list(kw.get("ignore_upstreams") or []))
        return LLMResponse(next(answers), [], model, "openrouter", 2_000, 10, served_by="DeepInfra")

    prov.complete = complete  # type: ignore[method-assign]
    events: list[tuple[str, dict]] = []
    router = _router(prov, events)
    got = await router.complete("worker", [Message("user", "Responda em JSON.")])
    assert got.response.content == '{"ok": true}'
    assert [t for t, _ in events if t == "llm.garbled"] == ["llm.garbled"]
    assert "deepinfra" in prov.ignored[-1]


def test_text_dense_in_digits_is_not_a_wrong_count_but_two_tokens_a_character_is():
    """SP-040: SF-060's Worker read sprite grids, about one token per character, and Xiaomi itself
    billed MiMo Pro 155k tokens for 152k characters; the old rule ("more tokens than
    characters") left Xiaomi and GMICloud out. Novita billed two per character (SP-036)."""
    from loompa.llm.router import overcounted

    grid = [Message("user", "[0,0,1,1,0,0,1,1,0,0]," * 7_000)]  # 154k characters
    assert not overcounted(155_000, grid, None)
    assert overcounted(310_000, grid, None)


def test_an_exclusion_for_a_count_the_rule_now_reads_as_sound_is_not_restored():
    router = _router(_Upstream())
    at = datetime.now(UTC).isoformat()
    events = [
        {"type": "llm.overcounted", "created_at": at,
         "payload": {"served_by": "Xiaomi", "tokens": 254_975, "chars": 152_311}},
        {"type": "llm.upstream_avoided", "created_at": at,
         "payload": {"provider": "openrouter", "upstream": "xiaomi", "rest_s": 21600}},
        {"type": "llm.overcounted", "created_at": at,
         "payload": {"served_by": "Novita", "tokens": 363_000, "chars": 180_000,
                     "first_call": True}},
        {"type": "llm.upstream_avoided", "created_at": at,
         "payload": {"provider": "openrouter", "upstream": "novita", "rest_s": 21600}},
    ]  # fmt: skip
    router.remember_rested(events, at)
    assert router._skipped_upstreams("openrouter", "xiaomi/mimo-v2.6-pro") == ["novita"]


async def test_a_count_grown_inside_one_session_is_measured_not_a_reason_to_leave():
    """SP-040: on every upstream of MiMo Pro the billed input grew call by call within a session
    (0.35 to 1.8 tokens per character) and fell back on the first call after a switch; only a
    session's first call on an upstream is judged."""
    prov = _Upstream()
    prov.upstream = "Xiaomi"
    billed = iter([30_000, 70_000, 120_000])

    async def complete(model, messages, **kw):  # type: ignore[no-untyped-def]
        prov.ignored.append(list(kw.get("ignore_upstreams") or []))
        return LLMResponse("ok", [], model, "openrouter", next(billed), 10, served_by="Xiaomi")

    prov.complete = complete  # type: ignore[method-assign]
    events: list[tuple[str, dict]] = []
    router = _router(prov, events)
    history = [Message("user", "x" * 60_000)]
    with llm_session("SF-1:Worker Loompa", loop="l1"):
        for n in range(3):
            history.append(Message("assistant", f"passo {n}"))
            await router.complete("worker", list(history))
    kinds = [t for t, _ in events if t in ("llm.overcounted", "llm.hidden_context")]
    assert kinds == ["llm.hidden_context"]  # 120k for 60k characters, but not a first call
    assert not [t for t, _ in events if t == "llm.upstream_avoided"]


def test_a_cache_exclusion_older_than_six_hours_comes_back_after_a_restart(tmp_path):
    """SP-040: Cohere was left out of MiMo Flash for three days at 18:51; a restart at night
    read back only six hours of events and the factory learned it again, paying the misses."""
    from types import SimpleNamespace

    from loompa.engine.context import EngineContext
    from loompa.store import Store

    store = Store(tmp_path / "state.db")
    seen: list[dict] = []
    ctx = SimpleNamespace(
        store=store,
        slug="f",
        router=SimpleNamespace(remember_rested=lambda events, now: seen.extend(events)),
    )
    store.emit("f", "llm.upstream_avoided", provider="openrouter", upstream="cohere",
               for_model="xiaomi/mimo-v2.6-flash", reason="cache", rest_s=3 * 86400)  # fmt: skip
    old = (datetime.now(UTC) - timedelta(hours=10)).isoformat()
    store._x("UPDATE events SET created_at = ? WHERE type = 'llm.upstream_avoided'", (old,))
    EngineContext._remember_rested(ctx)  # type: ignore[arg-type]
    assert [e["payload"]["upstream"] for e in seen] == ["cohere"]


async def test_a_server_error_through_openrouter_is_tried_once_more_before_the_backup():
    """SP-040: one 502 on MiMo Flash sent the Worker to Claude Haiku for five minutes, 28 calls
    at ten times the cost; tried again, OpenRouter serves the same model from another upstream."""
    from loompa.llm.providers import LLMError

    prov = _Upstream()
    answers = iter([LLMError("openrouter: 502 bad gateway", status=502, retryable=True), "ok"])

    async def complete(model, messages, **kw):  # type: ignore[no-untyped-def]
        a = next(answers)
        if isinstance(a, LLMError):
            raise a
        return LLMResponse(a, [], model, "openrouter", 2_000, 10, served_by="DeepInfra")

    prov.complete = complete  # type: ignore[method-assign]
    cfg = default_config()
    main = ModelCandidate(provider="openrouter", model="xiaomi/mimo-v2.6-flash")
    backup = ModelCandidate(provider="openrouter", model="anthropic/claude-haiku-5.5")
    cfg.models.tiers = {t: [main, backup] for t in ("tier1", "tier2", "tier3")}
    cfg.models.matrix = {
        c: {t: [main, backup] for t in ("tier1", "tier2", "tier3")} for c in ALL_CLUSTERS
    }
    router = ModelRouter(cfg, providers={"openrouter": prov})
    rc = await router.complete("worker", [Message("user", "x")])
    assert rc.candidate.model == "xiaomi/mimo-v2.6-flash"
    assert not router._cooldown  # nothing rested


async def test_in_the_middle_of_a_task_an_error_is_waited_out_on_the_same_model():
    """The Founder, 05/11: a failed call in the middle of a task waits 10 s, 30 s, 1 min and
    2 min on the same model before giving up its cache; the task's first call hands on at once
    (19/10)."""
    from loompa.llm.providers import LLMError

    prov = _Upstream()
    plan: list = []

    async def complete(model, messages, **kw):  # type: ignore[no-untyped-def]
        a = plan.pop(0)
        if isinstance(a, LLMError):
            raise a
        return LLMResponse(a, [], model, "openrouter", 2_000, 10, served_by="DeepInfra")

    prov.complete = complete  # type: ignore[method-assign]
    cfg = default_config()
    cfg.models.mid_task_retry_s = [0, 0, 0, 0]
    main = ModelCandidate(provider="openrouter", model="xiaomi/mimo-v2.6-flash")
    backup = ModelCandidate(provider="openrouter", model="anthropic/claude-haiku-5.5")
    cfg.models.tiers = {t: [main, backup] for t in ("tier1", "tier2", "tier3")}
    cfg.models.matrix = {
        c: {t: [main, backup] for t in ("tier1", "tier2", "tier3")} for c in ALL_CLUSTERS
    }
    events: list[tuple[str, dict]] = []
    router = ModelRouter(
        cfg, providers={"openrouter": prov}, on_event=lambda t, **kw: events.append((t, kw))
    )
    down = lambda: LLMError("openrouter: 502 bad gateway", status=502, retryable=True)  # noqa: E731
    with llm_session("SF-1:Worker Loompa", loop="l1"):
        plan[:] = ["primeira"]
        await router.complete("worker", [Message("user", "x")])
        plan[:] = [down(), down(), down(), "voltou"]  # three waits, then it answers
        rc = await router.complete("worker", [Message("user", "x"), Message("assistant", "a")])
    assert rc.candidate.model == "xiaomi/mimo-v2.6-flash" and not router._cooldown
    assert [kw["wait_s"] for t, kw in events if t == "llm.retry"] == [0, 0, 0]
    # a task's first call: no cache to lose, no waits; one more try through OpenRouter (another
    # upstream), then the backup takes it
    with llm_session("SF-2:Worker Loompa", loop="l2"):
        plan[:] = [down(), down(), "da reserva"]
        rc = await router.complete("worker", [Message("user", "y")])
    assert rc.candidate.model == "anthropic/claude-haiku-5.5"


async def test_the_cache_board_comes_back_after_a_restart_from_the_usage_rows(tmp_path):
    """SP-040: the board lived in memory and every restart started it from zero, so MiMo Pro's
    upstreams, with few calls a loop, were never judged; each measured call now keeps its mark
    with its usage row and a new router rebuilds the board, after the last exclusion only."""
    from loompa.finance.tracker import CostTracker
    from loompa.store import Store

    store = Store(tmp_path / "state.db")
    prov = _Upstream()  # Cohere, reads back nothing
    router = _router(prov)
    router.tracker = CostTracker(store, router.config, "f")
    router.cache_board = CacheBoard()
    history = [Message("system", "s" * 4000), Message("user", "u" * 4000)]
    for n in range(12):
        with llm_session("SF-1:Worker Loompa", loop=f"loop-{n // 4}"):
            history.append(Message("assistant", f"step {n}"))
            await router.complete("worker", list(history))
    rows = store.usage_window("f", "2000-01-01", "2100-01-01")
    assert sum('"board"' in (r["cache_loss"] or "") for r in rows) >= 6
    fresh = _router(_Upstream())
    fresh.cache_board = CacheBoard()
    assert (
        fresh.rebuild_cache_board(rows, [])
        == router.cache_board.rate("xiaomi/mimo-v2.6-flash", "cohere")[1]
    )
    assert fresh.cache_board.rate("xiaomi/mimo-v2.6-flash", "cohere") == router.cache_board.rate(
        "xiaomi/mimo-v2.6-flash", "cohere"
    )
    # marks from before the upstream's last exclusion stay out
    later = [{"created_at": "2100-01-01", "payload": {"reason": "cache", "upstream": "cohere",
                                                     "for_model": "xiaomi/mimo-v2.6-flash"}}]  # fmt: skip
    again = _router(_Upstream())
    again.cache_board = CacheBoard()
    assert again.rebuild_cache_board(rows, later) == 0
