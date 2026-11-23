"""ADR-0097: reasoning off by default and on once a task failed or stalled (the founder's hybrid,
23/11), with "off" translated for each model instead of a value only MiMo takes."""

from __future__ import annotations

import pytest

from loompa.agents.worker import thinks_off
from loompa.config.schema import ModelCandidate
from loompa.llm import modelsdev
from loompa.llm.modelsdev import ModelCard
from loompa.llm.router import NO_THINKING
from test_engine import factory, make_ctx  # noqa: F401


def test_the_worker_thinks_from_a_tasks_second_try(factory):  # noqa: F811
    config = factory.config
    config.worker.thinking_off = True
    assert thinks_off(config, 1) and not thinks_off(config, 2) and not thinks_off(config, 3)
    config.worker.thinking_off = False
    assert not thinks_off(config, 1)


@pytest.mark.parametrize(
    ("efforts", "expected"),
    [
        (("none", "low", "high"), "none"),  # takes "none": off
        (("minimal", "low", "high"), "minimal"),  # cannot turn off: its lightest
        (("low", "high", "max"), "low"),
        ((), NO_THINKING),  # a toggle (MiMo) or no list: none, read as off
    ],
)
def test_no_reasoning_is_what_each_model_takes(factory, monkeypatch, efforts, expected):  # noqa: F811
    ctx = make_ctx(factory)
    monkeypatch.setattr(
        "loompa.llm.router.modelsdev_card",
        lambda config, provider, model: ModelCard(provider=provider, id=model, efforts=efforts),
    )
    cand = ModelCandidate(provider=next(iter(factory.config.providers)), model="x")
    assert ctx.router.no_thinking(cand) == expected


def test_no_reasoning_on_anthropics_own_api_asks_for_none(factory, monkeypatch):  # noqa: F811
    from loompa.llm.providers import AnthropicProvider

    ctx = make_ctx(factory)
    monkeypatch.setattr(ctx.router, "provider", lambda name: AnthropicProvider.__new__(AnthropicProvider))
    assert ctx.router.no_thinking(ModelCandidate(provider="anthropic", model="claude")) == ""
    assert modelsdev  # imported for the patch target's module


async def test_a_role_switched_off_thinks_on_a_retry_or_a_correction(factory):  # noqa: F811
    from loompa.agents.architect import ArchitectAgent
    from loompa.agents.revision import Revision
    from loompa.engine.state import StoryState
    from loompa.llm import providers

    efforts: list = []
    real = providers.MockProvider.complete

    async def spy(self, model, messages, **kw):
        efforts.append(kw.get("reasoning_effort"))
        return await real(self, model, messages, **kw)

    mp = pytest.MonkeyPatch()
    mp.setattr(providers.MockProvider, "complete", spy)
    try:
        ctx = make_ctx(factory, lambda *a: '{"ok": true}')
        ctx.config.schedule.thinking_off_roles = ["architect"]
        agent = ArchitectAgent(ctx)
        state = StoryState(story_id="S-1", title="t")
        await agent.ask_json_with_tools("Plan. Respond with JSON only.", "x", agent.explore_tools(), story=state)
        first = list(efforts)
        efforts.clear()
        await agent.ask_json_with_tools(
            "Plan. Respond with JSON only.", "x", agent.explore_tools(), story=state, retry=True
        )
        retried = list(efforts)
        efforts.clear()
        await agent.ask_json_with_tools(
            "Plan. Respond with JSON only.", "x", agent.explore_tools(), story=state,
            revision=Revision("plan", note="falta o critério 2"),
        )  # fmt: skip
        corrected = list(efforts)
    finally:
        mp.undo()
    assert first and set(first) <= {"none", NO_THINKING}
    assert "none" not in retried and "none" not in corrected
    await ctx.aclose()
