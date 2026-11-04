"""The Architect diagnoses before the founder is asked, and gives an opinion on cost (ADR-0074)."""

from __future__ import annotations

import json
from typing import Any

from loompa.agents.dryrun import dry_run_script
from loompa.comms import FounderAnswer
from loompa.engine import load_state
from loompa.engine.graph import (
    AMEND_KEY,
    AMEND_SOURCE_KEY,
    DIAGNOSES_KEY,
    PRECLIMB_KEY,
    STRUCTURAL_DIAGNOSED_KEY,
    apply_founder_answer,
    climb,
    cost_cap_block,
)
from loompa.llm import Message
from test_engine import factory, make_ctx, seed_story  # noqa: F401

TASK_FAILED = "Task T5 was stopped before `done`: it repeated lookups 6 times"


def _architect(answer: dict[str, Any], seen: list[str] | None = None):
    def script(model: str, messages: list[Message], tools: Any) -> Any:
        last = messages[-1].content
        if "## The last failure" in last or "## Measured by the factory" in last:
            if seen is not None:
                seen.append(last)
            return json.dumps(answer)
        return dry_run_script(model, messages, tools)

    return script


def _diagnosis(action: str, **kw: Any) -> dict[str, Any]:
    return {
        "action": action,
        "change": kw.get("change", ""),
        "why": kw.get("why", "A tarefa é grande demais para uma passada."),
        "options": kw.get("options", []),
        "recommend": kw.get("recommend", "skip"),
        "next_steps": kw.get("next_steps", ""),
    }


async def _spent_task(ctx, sid: str):
    state = load_state(ctx, sid)
    state.extra["task_attempts"] = {"5": 5}
    return state


async def test_a_change_the_architect_names_goes_on_without_the_founder(factory):  # noqa: F811
    seen: list[str] = []
    ctx = make_ctx(factory, _architect(_diagnosis("change", change="Split T5 in two tasks."), seen))
    sid = seed_story(ctx, "Sprites")
    state = await _spent_task(ctx, sid)
    state = await climb(ctx, state, TASK_FAILED, executive="x", task_level=True, task=5)
    assert state.blocked_message_id is None and state.phase == "dev"
    assert state.extra[AMEND_KEY] == "Split T5 in two tasks."
    # the amendment is the Architect's own, not the founder's (tamagotchi SF-054, SP-036)
    assert state.extra[AMEND_SOURCE_KEY] == "diagnosis"
    assert state.extra["task_attempts"]["5"] == 1  # fresh tries: it is not the same attempt
    assert state.extra[DIAGNOSES_KEY] == 1
    assert "## Measured by the factory" in seen[0]
    # its spend is the story's, outside the cap (ADR-0074 §6)
    sources = {
        r["source"] for r in ctx.store._q("SELECT source FROM usage WHERE story_id = ?", (sid,))
    }
    assert "review" in sources
    await ctx.aclose()


async def test_when_the_founder_must_decide_the_note_says_why_and_never_recommends_retry(
    factory,  # noqa: F811
):
    ctx = make_ctx(factory, _architect(_diagnosis("founder", recommend="skip")))
    sid = seed_story(ctx, "Sprites")
    state = await _spent_task(ctx, sid)
    state = await climb(ctx, state, TASK_FAILED, executive="x", task_level=True, task=5)
    msg = ctx.store.get_message(state.blocked_message_id)
    rec = [o.key for o in msg.options if o.recommended]
    assert rec == ["skip"]
    await ctx.aclose()


async def test_the_third_diagnosis_is_the_brake(factory):  # noqa: F811
    ctx = make_ctx(factory, _architect(_diagnosis("change", change="again")))
    sid = seed_story(ctx, "Sprites")
    state = await _spent_task(ctx, sid)
    state.extra[DIAGNOSES_KEY] = 2
    state = await climb(ctx, state, TASK_FAILED, executive="x", task_level=True, task=5)
    assert state.blocked_message_id
    routed = ctx.store.story_events(sid, ("triage.routed",))
    assert routed[-1]["payload"]["route"] == "wonka"
    await ctx.aclose()


async def test_before_a_task_climbs_the_architect_may_change_it_instead(factory):  # noqa: F811
    ctx = make_ctx(factory, _architect(_diagnosis("change", change="Allow tests/a.test.js.")))
    sid = seed_story(ctx, "Sprites")
    state = load_state(ctx, sid)
    state.extra["task_attempts"] = {"5": 3}  # failed twice on its base tier
    state = await climb(ctx, state, TASK_FAILED, executive="x", task_level=True, task=5)
    assert state.extra[AMEND_KEY] == "Allow tests/a.test.js."
    assert state.extra[PRECLIMB_KEY] == ["5"]
    # once per task: the next time it climbs as before
    state.extra["task_attempts"] = {"5": 3}
    state.extra.pop(AMEND_KEY)
    state = await climb(ctx, state, TASK_FAILED, executive="x", task_level=True, task=5)
    assert AMEND_KEY not in state.extra
    await ctx.aclose()


async def test_a_cost_note_carries_the_measured_facts_and_a_justified_recommendation(
    factory,  # noqa: F811
):
    opinion = {
        "going_well": False,
        "justified": False,
        "assessment": "As tarefas param no mesmo ponto.",
        "recommend": "change",
        "change": "Rewrite T5 around the existing module.",
        "why": "Seguir igual repete o obstáculo.",
        "next_steps": "Ajustar o plano e retomar a tarefa 5.",
    }
    ctx = make_ctx(factory, _architect(opinion))
    sid = seed_story(ctx, "Sprites")
    state = load_state(ctx, sid)
    state.tasks_total = 6
    state = await cost_cap_block(ctx, state, 3.21)
    msg = ctx.store.get_message(state.blocked_message_id)
    assert "O que foi medido:" in msg.context and "Parecer do Arquiteto" in msg.context
    assert "Como seguir: Ajustar o plano" in msg.context
    assert [o.key for o in msg.options if o.recommended] == ["change"]
    state = apply_founder_answer(ctx, state, msg, FounderAnswer(option_key="change"))
    assert state.extra[AMEND_KEY] == "Rewrite T5 around the existing module."
    await ctx.aclose()


async def test_after_a_structural_failure_the_architect_changes_the_way_before_the_same_tier(
    factory,  # noqa: F811
):
    """Cost analysis of November, C9: a structural failure (the fence, the self-check's demands)
    stayed on its tier, but the diagnosis came only before tier 1, so the second try ran into the
    same thing (SF-059's task 9). Now the Architect changes what is in the way first, once."""
    from loompa.agents.worker import STRUCTURAL_TASKS_KEY

    seen: list[str] = []
    ctx = make_ctx(
        factory, _architect(_diagnosis("change", change="Name the test by its criterion."), seen)
    )
    sid = seed_story(ctx, "Sprites")
    state = load_state(ctx, sid)
    state.extra["task_attempts"] = {"5": 2}  # failed once on its base tier
    state.extra[STRUCTURAL_TASKS_KEY] = ["5"]
    state = await climb(ctx, state, TASK_FAILED, executive="x", task_level=True, task=5)
    assert state.extra[AMEND_KEY] == "Name the test by its criterion."
    assert state.extra["task_attempts"] == {"5": 2}  # a second failure still climbs
    assert state.extra[STRUCTURAL_DIAGNOSED_KEY] == ["5"] and len(seen) == 1
    state.extra.pop(AMEND_KEY)
    state = await climb(ctx, state, TASK_FAILED, executive="x", task_level=True, task=5)
    assert AMEND_KEY not in state.extra and len(seen) == 1  # once per task


async def test_a_capacity_failure_gets_no_diagnosis_before_the_same_tier(factory):  # noqa: F811
    seen: list[str] = []
    ctx = make_ctx(factory, _architect(_diagnosis("change", change="x"), seen))
    sid = seed_story(ctx, "Sprites")
    state = load_state(ctx, sid)
    state.extra["task_attempts"] = {"5": 2}
    state = await climb(ctx, state, TASK_FAILED, executive="x", task_level=True, task=5)
    assert AMEND_KEY not in state.extra and not seen
