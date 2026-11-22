"""Wonka reviews the factory when a stop carries its signals (ADR-0074 §4, §7)."""

from __future__ import annotations

import json
from typing import Any

from loompa.agents.dryrun import dry_run_script
from loompa.agents.wonka import loompa_source
from loompa.comms import FounderAnswer
from loompa.config.schema import ModelCandidate
from loompa.config.store import ConfigStore
from loompa.engine import load_state
from loompa.engine.graph import (
    AMEND_KEY,
    STALL_KEY,
    BlockedReason,
    _progress,
    apply_founder_answer,
    block,
)
from loompa.factory_health import hub_book
from loompa.llm import Message
from test_engine import factory, make_ctx, seed_story  # noqa: F401

CRASH = "KeyError: 'problems'\nTraceback (most recent call last):\n  File \"graph.py\", line 9"

READING = {
    "verdict": "factory",
    "what_happened": "A etapa quebrou dentro do próprio código da fábrica.",
    "opinion": "O motor tenta alterar um valor que não pode mudar.",
    "recommend": "change",
    "change": "Skip the review step until the factory is fixed.",
    "why": "Tentar de novo bate no mesmo defeito.",
    "next_steps": "Seguir sem essa etapa; corrigir a fábrica numa sessão.",
    "finding": {
        "title": "Etapa quebra ao gravar problemas",
        "detail": "O motor altera um registro imutável.",
        "area": "engine/graph.py",
        "severity": "high",
        "fix": "Copiar o registro antes de alterar.",
    },
}


def _wonka(reading: dict[str, Any], seen: list[str] | None = None):
    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if "<!-- role:wonka -->" in messages[0].content:
            if seen is not None:
                seen.append(messages[-1].content)
            return json.dumps(reading)
        return dry_run_script(model, messages, tools)

    return script


async def test_a_crash_in_loompa_reaches_the_founder_with_wonka_s_reading(factory):  # noqa: F811
    seen: list[str] = []
    ctx = make_ctx(factory, _wonka(READING, seen))
    sid = seed_story(ctx, "Sprites")
    state = await block(
        ctx, load_state(ctx, sid), BlockedReason.PERSISTENT_FAILURE, CRASH, resume="dev"
    )
    msg = ctx.store.get_message(state.blocked_message_id)
    assert msg.context.startswith("Revisão da fábrica (Wonka):")
    assert "registrado na lista de defeitos da fábrica" in msg.context
    assert [o.key for o in msg.options if o.recommended] == ["change"]
    assert "## Measured by the factory" in seen[0] and "## The stop now" in seen[0]
    # the factory's fault is in factory health, for a development session to fix
    found = [r for r in hub_book().findings(status="open") if r["signal"] == "wonka"]
    assert found and found[0]["title"] == "Etapa quebra ao gravar problemas"
    assert found[0]["fix"] == "Copiar o registro antes de alterar."
    reads = ctx.store.story_events(sid, ("wonka.read",))
    assert reads and reads[0]["payload"]["verdict"] == "factory"
    # the founder takes the change: it reaches the plan, with fresh tries
    state = apply_founder_answer(ctx, state, msg, FounderAnswer(option_key="change"))
    assert state.extra[AMEND_KEY] == READING["change"] and state.phase == "dev"
    await ctx.aclose()


async def test_wonka_reads_a_story_once_a_sprint_and_the_next_note_says_so(factory):  # noqa: F811
    seen: list[str] = []
    ctx = make_ctx(factory, _wonka(READING, seen))
    sid = seed_story(ctx, "Sprites")
    state = await block(
        ctx, load_state(ctx, sid), BlockedReason.PERSISTENT_FAILURE, CRASH, resume="dev"
    )
    state = await block(ctx, state, BlockedReason.PERSISTENT_FAILURE, CRASH, resume="dev")
    msg = ctx.store.get_message(state.blocked_message_id)
    assert len(seen) == 1
    assert msg.context.startswith("O Wonka já revisou esta história neste sprint")
    await ctx.aclose()


async def test_the_third_stop_at_the_same_point_goes_to_wonka_not_the_backlog(factory):  # noqa: F811
    reading = {**READING, "verdict": "story", "recommend": "skip", "finding": None}
    ctx = make_ctx(factory, _wonka(reading))
    sid = seed_story(ctx, "Sprites")
    state = load_state(ctx, sid)
    state.extra[STALL_KEY] = {"at": _progress(ctx, state), "count": 2}
    state = await block(ctx, state, BlockedReason.QUESTION, "same question again", options=["A"])
    assert state.blocked_message_id  # asked, with the reading, not parked
    msg = ctx.store.get_message(state.blocked_message_id)
    assert "Revisão da fábrica (Wonka):" in msg.context
    assert [o.key for o in msg.options if o.recommended] == ["skip"]
    await ctx.aclose()


def test_wonka_reads_loompa_s_own_source_on_the_hub_s_model_first(hub):
    assert (loompa_source() / "engine" / "graph.py").is_file()
    store = ConfigStore()
    store.set_wonka_models([ModelCandidate(provider="openrouter", model="some/strong-model")])
    assert [m.model for m in store.wonka_models()] == ["some/strong-model"]


def test_the_router_puts_the_hub_s_wonka_models_before_the_factory_s_tier_1(factory):  # noqa: F811
    from loompa.llm.router import ModelRouter

    ConfigStore().set_wonka_models([ModelCandidate(provider="openrouter", model="hub/wonka")])
    tier, cands = ModelRouter(factory.config).candidates("wonka", task="wonka.review")
    assert tier == "tier1" and cands[0].model == "hub/wonka" and len(cands) > 1
    _, worker = ModelRouter(factory.config).candidates("worker")
    assert all(c.model != "hub/wonka" for c in worker)


async def test_the_founder_s_review_runs_whatever_the_room_and_returns_on_the_note(factory):  # noqa: F811
    """ "Pedir revisão da fábrica" (ADR-0074 §8): asked by the founder, it runs past the limits,
    and the note, still open, comes back with the reading and its recommendation."""
    from loompa.engine.graph import founder_review

    reading = {**READING, "recommend": "skip"}
    ctx = make_ctx(factory, _wonka(reading))
    sid = seed_story(ctx, "Sprites")
    state = await block(
        ctx, load_state(ctx, sid), BlockedReason.QUESTION, "which file?", options=["A"]
    )
    for _ in range(12):  # the sprint's room long spent
        ctx.store.emit(ctx.slug, "wonka.read", story_id="S-x", sprint_id=None, cost_usd=0.2)
    await founder_review(ctx, state.blocked_message_id)
    msg = ctx.store.get_message(state.blocked_message_id)
    assert msg.answer is None and msg.context.startswith("Revisão da fábrica (Wonka):")
    assert [o.key for o in msg.options if o.recommended] == ["skip"]
    reads = ctx.store.story_events(sid, ("wonka.read",))
    assert reads[-1]["payload"]["asked"] is True
    await ctx.aclose()


def _sprint(monkeypatch, *sids: str) -> None:
    """Both stories in the running sprint SP-1."""
    from loompa.engine import graph

    monkeypatch.setattr(graph, "sprint_of_story", lambda ctx, sid: "SP-1" if sid in sids else None)


async def test_a_stop_another_story_had_read_to_an_open_fault_takes_that_reading(
    factory,  # noqa: F811
    monkeypatch,
):
    """The same defect stopping two stories of a sprint is read once (plan, Wonka flow §2)."""
    seen: list[str] = []
    ctx = make_ctx(factory, _wonka(READING, seen))
    first, second = seed_story(ctx, "Sprites"), seed_story(ctx, "Sons")
    _sprint(monkeypatch, first, second)
    await block(ctx, load_state(ctx, first), BlockedReason.PERSISTENT_FAILURE, CRASH, resume="dev")
    state = await block(
        ctx, load_state(ctx, second), BlockedReason.PERSISTENT_FAILURE, CRASH, resume="dev"
    )
    assert len(seen) == 1  # no second model call
    msg = ctx.store.get_message(state.blocked_message_id)
    assert f"já foi revisada na {first}" in msg.context
    assert [o.key for o in msg.options if o.recommended] == ["skip"]  # the change was the other's
    (read,) = ctx.store.story_events(second, ("wonka.read",))
    assert read["payload"]["reused_from"] == first and read["payload"]["cost_usd"] == 0
    await ctx.aclose()


async def test_the_founder_s_request_reads_even_a_known_stop(factory, monkeypatch):  # noqa: F811
    from loompa.engine.graph import wonka_reads

    seen: list[str] = []
    ctx = make_ctx(factory, _wonka(READING, seen))
    first, second = seed_story(ctx, "Sprites"), seed_story(ctx, "Sons")
    _sprint(monkeypatch, first, second)
    await block(ctx, load_state(ctx, first), BlockedReason.PERSISTENT_FAILURE, CRASH, resume="dev")
    state = load_state(ctx, second)
    state.blocked_reason = BlockedReason.PERSISTENT_FAILURE
    await wonka_reads(ctx, state, why="asked", technical=CRASH, asked=True)
    assert len(seen) == 2
    await ctx.aclose()


def test_wonka_reads_what_the_self_check_sent_the_worker_back_for(factory):  # noqa: F811
    """SF-059 (SP-039): three passes held to the plan's test names; without the self-check's own
    list, Wonka blamed a plan cut by the prompt's room."""
    from loompa.agents.wonka import evidence
    from loompa.engine.state import StoryState

    ctx = make_ctx(factory)
    sid = seed_story(ctx, "Festa")
    ctx.emit("worker.task_started", story_id=sid, task=9, origin="worker", text="Adaptar testes")
    name = "Traceability: the plan proves criterion 1 with the test “festa no dia” in t.test.js"
    ctx.emit("worker.dod_incomplete", story_id=sid, task=9, missing=[name])
    text = evidence(ctx, StoryState(story_id=sid, title="Festa"), None, "parado", "laço")
    assert "worker.task_started" in text
    assert "self-check sent the Worker back for" in text and "festa no dia" in text


def test_wonka_reads_which_stories_wait_on_the_stopped_one(factory):  # noqa: F811
    """S-001, finding 342: a "skip" on SF-004 would have held SF-005..007, and Wonka did not know."""
    from loompa.agents.product_owner import ProductOwnerAgent
    from loompa.agents.wonka import evidence
    from loompa.engine.state import StoryState

    ctx = make_ctx(factory)
    base = seed_story(ctx, "Ouvir um tema")
    after = seed_story(ctx, "Como ouvir")
    ProductOwnerAgent(ctx).set_dependencies(after, [base])
    text = evidence(ctx, StoryState(story_id=base, title="Ouvir"), None, "parado", "laço")
    assert f"## Stories waiting on this one\n- {after} (Como ouvir)" in text


async def test_an_answer_given_while_wonka_reads_is_not_undone_by_the_reading(factory, monkeypatch):  # noqa: F811
    """SB-018 (tamagotchi, 07/11): the founder asked for a factory review, then approved the
    delivery while Wonka read; the story merged and went DONE, and the review, finishing 15
    minutes later, saved the copy it had loaded before reading: back to AWAITING_FOUNDER."""
    from loompa.engine import graph
    from loompa.engine.scheduler import save_state
    from loompa.engine.state import Stage

    ctx = make_ctx(factory, _wonka(READING))
    sid = seed_story(ctx, "Sprites")
    state = await block(
        ctx, load_state(ctx, sid), BlockedReason.QUESTION, "which file?", options=["A"]
    )
    mid = state.blocked_message_id

    async def slow_reading(ctx, state, **kw):  # noqa: ANN001
        # meanwhile the founder answers and the engine finishes the story
        msg = ctx.store.get_message(mid)
        msg.answer = FounderAnswer(option_key="A")
        ctx.store.put_message(msg)
        done = load_state(ctx, sid)
        done.stage, done.blocked_message_id = Stage.DONE, None
        save_state(ctx, done, "founder_answer")
        return {**READING, "recommend": "change", "change": "x"}

    monkeypatch.setattr(graph, "wonka_reads", slow_reading)
    await graph.founder_review(ctx, mid)
    after = load_state(ctx, sid)
    assert after.stage == Stage.DONE and after.blocked_message_id is None
    assert after.extra[graph.WONKA_KEY]["recommend"] == "change"  # the reading is kept on it
    await ctx.aclose()
