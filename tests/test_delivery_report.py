"""The delivery report (Founder, 29/10): measured facts, the reservations explained, and the
reservations settled by one Worker round before the founder is asked."""

from __future__ import annotations

import pytest

from loompa.comms import compose_delivery_message
from loompa.delivery_report import facts, fixable, is_vision, open_findings, render
from loompa.engine.state import QAVerdict, StoryState
from test_engine import factory  # noqa: F401

VISION = {
    "id": "UX-1",
    "severity": "medium",
    "text": "a page deviates (seen by the vision model, not blocking): the screen is missing",
}
CODE = {"id": "TEST-1", "severity": "medium", "text": "helper defined twice"}
NIT = {"id": "TEST-2", "severity": "low", "text": "vague name"}


def _state() -> StoryState:
    return StoryState(
        story_id="SF-1",
        title="Desenhar sprites",
        tasks_total=3,
        tasks_done=[1, 2, 3],
        qa_verdict=QAVerdict.CONCERNS,
        qa_findings=[CODE, VISION, NIT],
        failure_history=["the first check failed on a missing import"],
    )


def test_vision_findings_are_checked_not_fixed():
    assert is_vision(VISION) and not is_vision(CODE)
    state = _state()
    assert [f["id"] for f in open_findings(state)] == ["TEST-1", "UX-1"]  # no nits
    assert fixable(open_findings(state)) == [CODE]


def test_facts_carry_what_was_measured():
    text = "\n".join(facts(_state(), cost_usd=2.2))
    assert "3 of 3 done" in text and "vision model only" in text
    assert "missing import" in text and "US$ 2.20" in text


def test_report_without_the_model_still_names_verdict_and_tasks():
    out = render(_state(), None)
    assert "aprovada com ressalvas" in out and "3 de 3 tarefas" in out


def test_report_explains_each_reservation_and_the_advice():
    written = {
        "done": "Os três bichinhos agora têm desenho.",
        "problems": ["Uma checagem falhou e foi corrigida."],
        "caveats": [
            {
                "what": "Um auxiliar de teste está repetido.",
                "implication": "Os testes ficam mais difíceis de manter.",
                "risk": "Nenhum para o jogo.",
                "if_accepted": "Unificar depois.",
            }
        ],
        "advice": "check",
        "advice_why": "Abra a página e veja se o gatinho aparece.",
    }
    out = render(_state(), written)
    for expected in ("O que foi feito", "Problemas no caminho", "Risco de aceitar", "Se aceitar"):
        assert expected in out
    assert "Confira antes de aceitar." in out


def test_hold_advice_recommends_the_request_for_changes():
    def options(advice: str):
        msg = compose_delivery_message(
            factory="f", story_id="SF-1", story_title="t", summary="ok", advice=advice, report="r"
        )
        return {o.key: o.recommended for o in msg.options}

    assert options("hold") == {"approve": False, "changes": True}
    assert options("accept") == {"approve": True, "changes": False}
    assert options("") == {"approve": True, "changes": False}


def test_wonka_activity_follows_the_latest_event_of_each_story():
    from datetime import UTC, datetime

    from loompa.store import Store
    from loompa.wonka_activity import activity_of

    store = Store(":memory:")

    def emit(type_: str, sid: str, **p):
        store.emit("f", type_, story_id=sid, **p)

    emit("wonka.started", "A", why="x", asked=True)
    emit("wonka.started", "B", why="y")
    emit("wonka.failed", "B", error="ConnectionError: down")
    emit("wonka.started", "C", why="z")
    emit("wonka.finished", "C", verdict="story", recommend="continue")
    got = activity_of(store, "f", datetime.now(UTC))
    assert [e["story_id"] for e in got["running"]] == ["A"] and got["running"][0]["asked"]
    assert got["failed"][0]["error"].startswith("ConnectionError")
    assert got["finished"][0]["verdict"] == "story"


async def test_a_paused_line_does_not_refuse_wonkas_review(factory):  # noqa: F811
    """29/10: "Pedir revisão da fábrica" pauses the line, and the pause refused Wonka's own call."""
    from loompa.llm import EnginePaused, Message
    from test_engine import make_ctx

    ctx = make_ctx(factory, dry_run=True)
    ctx.router.holding = True
    with pytest.raises(EnginePaused):
        await ctx.router.complete("worker", [Message(role="user", content="x")])
    await ctx.router.complete("wonka", [Message(role="user", content="x")], json_mode=True)
    await ctx.aclose()


def test_a_running_reading_shows_what_it_has_spent_so_far():
    from loompa.store import Store
    from loompa.wonka_activity import activity_of

    store = Store(":memory:")
    store.emit("f", "wonka.started", story_id="A", why="x")
    since = store.events_of_type("f", "wonka.started")[0]["created_at"]
    store._x(
        "INSERT INTO usage (factory, story_id, agent, role, provider, model, tier, cost_usd, created_at, source)"
        " VALUES ('f','A','wonka','wonka','p','m','t',0.37,?, 'review')",
        (since,),
    )
    assert activity_of(store, "f")["running"][0]["cost_usd"] == 0.37


def test_wonka_sees_the_loompa_commits_after_the_stops():
    """29/10: Wonka blamed a cut fixed the evening before, reading stops older than the fix."""
    from loompa.agents.wonka import loompa_commits

    assert loompa_commits("") == ""
    listed = loompa_commits("2026-10-28T00:00:00")
    assert "05ed022" in listed or listed == ""  # "" when Loompa is not a git checkout


def test_the_red_base_names_every_kind_of_story_merged():
    """29/10: `merged` came out empty after SF-036B's merge: only S- ids were read."""
    from loompa.engine.line import _STORY_IN_SUBJECT

    for subject, sid in (("feat(sf-036b): x", "SF-036B"), ("fix(sb-014): y", "SB-014"), ("feat(s-091): z", "S-091")):
        assert _STORY_IN_SUBJECT.match(subject).group(1).upper() == sid
    assert _STORY_IN_SUBJECT.match("merge: main na história") is None
