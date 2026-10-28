"""Layer 0 of the founder-note triage (proposal of 28/10, SP-033): rules measured in code."""

from __future__ import annotations

import json
from collections import defaultdict

from loompa.comms.answers import executable_options
from loompa.comms.executive import FounderMessage, MessageKind, Option
from loompa.store import now_iso
from loompa.trace import trace_dir
from loompa.triage import (
    WONKA_CALL_USD,
    Cause,
    Note,
    Origin,
    Route,
    cause_of,
    history,
    origin_of,
    route,
)
from test_engine import factory, make_ctx, seed_story  # noqa: F401

CODE_RETRY = [
    {"key": "retry", "label": "Tentar de novo", "recommended": True},
    {"key": "skip", "label": "Deixar para depois"},
    {"key": "drop", "label": "Cancelar"},
]
MODEL_OPTS = [o.model_dump() for o in executable_options(["Reenviar a tela", "Seguir sem ela"])]


def _note(**kw) -> Note:
    base = dict(
        story_id="SF-1",
        at="2026-10-28T17:46:00",
        reason="question",
        phase="dev",
        message_id="m1",
        title="t",
        options=MODEL_OPTS,
        answer=None,
        sprint_id="SP-1",
        outcome="DEV",
    )
    return Note(**{**base, **kw})


def _route(n: Note, seen=None, spent=None):
    return route(n, {} if seen is None else seen, spent or defaultdict(float))


def test_who_wrote_the_options_is_read_from_their_keys():
    assert origin_of(MODEL_OPTS) == Origin.MODEL
    assert origin_of(CODE_RETRY) == Origin.CODE
    approve = [{"key": "approve"}, {"key": "adjust"}, {"key": "drop"}]
    assert origin_of(approve) == Origin.CODE


def test_without_a_signal_a_model_s_options_go_to_the_architect_and_the_code_s_to_the_founder():
    assert _route(_note()).route == Route.ARCHITECT
    assert _route(_note(reason="spec_gaps", options=CODE_RETRY)).route == Route.FOUNDER


def test_a_question_asked_while_an_approved_screen_was_cut_goes_to_wonka():
    """SF-036B: the Worker asked the founder to resend the screen the factory cut."""
    v = _route(_note(asker="Worker Loompa", asker_cuts=["screen", "spec"]))
    assert v.route == Route.WONKA
    assert [s.code for s in v.strong] == ["S1"]
    spec_only = _route(_note(asker_cuts=["spec"]))
    assert spec_only.route == Route.ARCHITECT and not spec_only.strong


def test_a_file_the_branch_held_called_missing_goes_to_wonka():
    n = _note(options=CODE_RETRY, reason="cost_cap", missing_files=[{"path": "tests/a.test.js"}])
    assert _route(n).route == Route.WONKA


def test_the_same_stop_after_the_founder_s_answer_with_nothing_done_is_strong_and_demotes_retry():
    first = _note(options=CODE_RETRY, reason="persistent_failure", answer="retry")
    again = _note(
        options=CODE_RETRY,
        reason="persistent_failure",
        previous=first,
        progress={"tasks": 0, "commits": 0},
    )
    v = _route(again)
    assert v.route == Route.WONKA and v.demote_retry
    moved = _note(
        options=CODE_RETRY,
        reason="persistent_failure",
        previous=first,
        progress={"tasks": 2, "commits": 2},
    )
    assert _route(moved).route == Route.FOUNDER


def test_a_new_round_of_screens_after_adjust_is_not_a_repeat():
    first = _note(reason="design", options=[{"key": "approve"}], answer="adjust")
    again = _note(reason="design", options=[{"key": "approve"}], previous=first)
    assert _route(again).route == Route.FOUNDER


def test_a_cost_cap_passed_again_with_nothing_finished_is_strong():
    first = _note(reason="cost_cap", options=CODE_RETRY, answer="continue")
    idle = _note(reason="cost_cap", options=CODE_RETRY, previous=first, progress={"commits": 1})
    assert any(s.code == "S6" and s.strong for s in _route(idle).signals)
    done = _note(reason="cost_cap", options=CODE_RETRY, previous=first, progress={"tasks": 3})
    assert not any(s.code == "S6" and s.strong for s in _route(done).signals)


def test_the_provider_refusing_is_the_founder_s_money_never_wonka():
    n = _note(
        reason="persistent_failure",
        options=CODE_RETRY,
        technical="LLMError: Key limit exceeded (total limit)",
        missing_files=[{"path": "x"}],
    )
    v = _route(n)
    assert v.route == Route.FOUNDER and v.demote_retry


def test_wonka_reads_a_story_once_a_sprint_and_stops_at_the_hub_s_budget():
    """ADR-0075 §3: one budget per period for the whole hub, not per sprint."""
    from loompa.config.schema import WonkaBudget

    seen: dict = {}
    spent: defaultdict = defaultdict(float)
    budget = WonkaBudget(usd=1.0)
    cut = dict(asker_cuts=["screen"])
    assert route(_note(**cut), seen, spent, budget).route == Route.WONKA
    assert route(_note(**cut), seen, spent, budget).route == Route.ARCHITECT
    for i in range(int(budget.usd / WONKA_CALL_USD) - 1):
        assert route(_note(story_id=f"S-{i}", **cut), seen, spent, budget).route == Route.WONKA
    over = route(_note(story_id="S-last", **cut), seen, spent, budget)
    assert over.route == Route.ARCHITECT and over.capped
    # a new week: room again
    later = route(
        _note(story_id="S-next", at="2026-11-30T10:00:00+00:00", **cut), seen, spent, budget
    )
    assert later.route == Route.WONKA


def test_the_third_stop_at_the_same_point_is_the_brake_wonka_first_then_the_backlog():
    """ADR-0074 §4: the park of ADR-0037 §2 goes to Wonka; read already, the old rule stands."""
    seen: dict = {}
    spent: defaultdict = defaultdict(float)
    assert route(_note(parked=True), seen, spent).route == Route.WONKA
    assert route(_note(parked=True), seen, spent).route == Route.PARK


def test_a_persistent_failure_is_classified_by_the_code_s_own_record():
    assert (
        cause_of("LLMError: todos os modelos do tier falharam: x: conta sem saldo") == Cause.MONEY
    )
    assert cause_of("LLMError: todos os modelos do tier falharam: openrouter: falha de rede") == (
        Cause.NETWORK
    )
    assert cause_of("Approved, but merging into the base failed: CONFLICT") == Cause.MERGE
    crash = "FrozenInstanceError: cannot assign\nTraceback (most recent call last):\n  File x"
    assert cause_of(crash) == Cause.CRASH
    assert cause_of("Task T5 was stopped before `done`: it repeated lookups") == Cause.TASK
    # a test run's numbers are not a bill (SF-030B: "402" in a test count read as money)
    assert cause_of("[node:test] PASS (1402 passed)\n402 checks") == Cause.CHECKS


def test_a_crash_in_loompa_goes_to_wonka_and_money_to_the_founder_without_retry():
    crash = _note(
        reason="persistent_failure",
        options=CODE_RETRY,
        technical="KeyError: 'x'\nTraceback (most recent call last):",
    )
    assert _route(crash).route == Route.WONKA
    money = _note(
        reason="persistent_failure",
        options=CODE_RETRY,
        technical="LLMError: todos os modelos do tier falharam: m: conta sem saldo",
    )
    v = _route(money)
    assert v.route == Route.FOUNDER and v.demote_retry
    net = _note(
        reason="persistent_failure",
        options=CODE_RETRY,
        technical="LLMError: todos os modelos do tier falharam: openrouter: falha de rede",
    )
    assert _route(net).route == Route.FOUNDER and not _route(net).demote_retry


def _span(kind, name, start, attrs, **kw):
    return {
        "t": "span",
        "id": start[-6:] + name[:3],
        "kind": kind,
        "name": name,
        "start": start,
        "end": start,
        "status": "ok",
        "attrs": attrs,
        **kw,
    }


async def test_history_reads_the_stop_s_trace_and_the_branch(factory):  # noqa: F811
    """A question whose asker got a cut approved screen, after a read that called a file the
    branch held "no such file": both signals come out of the factory's own records."""
    ctx = make_ctx(factory)
    sid = seed_story(ctx, "Sprites")
    ctx.store.emit(ctx.slug, "story.stage", story_id=sid, stage="DEV", phase="dev")
    t = now_iso()
    lines = [
        {
            "t": "msg",
            "h": "p1",
            "role": "user",
            "content": "<!-- cut here by the factory's room: 7692 more characters of this screen -->",
        },
        {
            "t": "msg",
            "h": "r1",
            "role": "assistant",
            "content": "the screen is cut",
            "tool_calls": [{"name": "blocked", "arguments": {"options": ["Reenviar a tela"]}}],
        },
        _span(
            "tool",
            "read_file",
            t,
            {
                "agent": "Architect Loompa",
                "ok": False,
                "args": {"path": "app/calc.py"},
                "error": "error: no such file: app/calc.py",
            },
        ),
        _span("llm", "Worker Loompa", t, {"role": "worker", "messages": ["p1"], "response": "r1"}),
    ]
    path = trace_dir(ctx.root) / f"{sid}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in lines))
    msg = ctx.inbox(
        FounderMessage(
            factory=ctx.slug,
            story_id=sid,
            kind=MessageKind.BLOCKED,
            sender="Master Loompa",
            title="Decidir como seguir sem a tela",
            context="A tela veio cortada.",
            impact="As demais seguem.",
            options=executable_options(["Reenviar a tela"]) + [Option(key="x", label="y")],
        )
    )
    ctx.store.emit(ctx.slug, "story.blocked", story_id=sid, reason="question", message_id=msg.id)
    notes = history(ctx.root, ctx.slug)
    assert len(notes) == 1
    n = notes[0]
    assert n.asker == "Worker Loompa" and n.asker_cuts == ["screen"]
    assert [m["path"] for m in n.missing_files] == ["app/calc.py"]
    v = route(n, {}, defaultdict(float))
    assert v.route == Route.WONKA and {s.code for s in v.strong} == {"S1", "S2"}
    await ctx.aclose()


async def test_a_refusal_for_money_reaches_the_founder_saying_what_unblocks_it(factory):  # noqa: F811
    from loompa.engine import load_state
    from loompa.engine.graph import MONEY_RETRY_LABEL, BlockedReason, block

    ctx = make_ctx(factory)
    sid = seed_story(ctx, "Sprites")
    state = load_state(ctx, sid)
    state = await block(
        ctx,
        state,
        BlockedReason.PERSISTENT_FAILURE,
        "LLMError: todos os modelos do tier falharam: m: conta sem saldo",
        resume="dev",
    )
    msg = ctx.store.get_message(state.blocked_message_id)
    retry = next(o for o in msg.options if o.key == "retry")
    assert retry.label == MONEY_RETRY_LABEL and not retry.recommended
    routed = ctx.store.story_events(sid, ("triage.routed",))
    assert routed and routed[-1]["payload"]["cause"] == "money"
    await ctx.aclose()


async def test_try_again_on_a_task_past_its_tries_gives_it_two_more_above(factory):  # noqa: F811
    """SF-038B (28/10): "try again" ran one try and stopped again, four times in an hour."""
    from loompa.comms import FounderAnswer
    from loompa.engine import load_state
    from loompa.engine.graph import BlockedReason, apply_founder_answer, block

    ctx = make_ctx(factory)
    sid = seed_story(ctx, "Sprites")
    state = load_state(ctx, sid)
    state.extra["task_attempts"] = {"5": 5, "2": 1}
    state = await block(
        ctx,
        state,
        BlockedReason.PERSISTENT_FAILURE,
        "Task T5 was stopped before `done`",
        resume="dev",
    )
    msg = ctx.store.get_message(state.blocked_message_id)
    state = apply_founder_answer(ctx, state, msg, FounderAnswer(option_key="retry"))
    assert state.extra["task_attempts"] == {"5": 3, "2": 1}
    await ctx.aclose()
