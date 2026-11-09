"""SP-025 tamagotchi (20/10): defects seen while following the sprint as founder."""

from __future__ import annotations

import json
from typing import Any

from loompa.comms import (
    FounderMessage,
    MessageKind,
    backstage_remarks,
    drop_backstage,
    pt_money,
)
from loompa.factory import Factory
from loompa.worktrees.manager import fit_diff
from test_conversations import add, turn_script
from test_engine import factory, make_ctx  # noqa: F401


def _file(name: str, lines: int) -> str:
    body = "".join(f"+linha {n} de {name}\n" for n in range(lines))
    return f"diff --git a/{name} b/{name}\n--- a/{name}\n+++ b/{name}\n{body}"


def test_a_long_diff_keeps_the_head_of_every_file():
    """S-080: the judge's diff was cut at 16,000 chars and the tests at the end never reached it."""
    text = _file("src/casca.js", 30) + _file("tests/longo.test.js", 2000) + _file("src/b.js", 30)
    out = fit_diff(text, 8000)
    assert len(out) < 8200
    for name in ("src/casca.js", "tests/longo.test.js", "src/b.js"):
        assert f"+++ b/{name}" in out
    assert "linha 29 de src/b.js" in out  # a small file stays whole
    # no silent cut (ADR-0086): the cut file says so and names the whole diff
    from loompa import cuts

    assert "of this file cut here" in out and cuts.cited(out)
    assert cuts.whole(out.split('read_document("')[1].split('"')[0]) == text


def test_a_short_diff_is_unchanged():
    text = _file("a.js", 3)
    assert fit_diff(text, 8000) == text


# --------------------------------------------------- findings 84-90 (SP-025, 20/10)


def test_money_for_the_founder_has_a_decimal_comma():
    """89: "US$ 0.01", "teto de US$ 1.50" and the whole sprint report read dot decimals."""
    assert pt_money("US$ 0.01 e teto de US$ 1.50; US$ 1,234.56") == (
        "US$ 0,01 e teto de US$ 1,50; US$ 1.234,56"
    )
    assert pt_money("a versão 1.5 custa US$ 3") == "a versão 1.5 custa US$ 3"
    msg = FounderMessage(title="Teto de US$ 1.50", context="Gasto US$ 1.61.", impact="")
    assert msg.title == "Teto de US$ 1,50" and msg.context == "Gasto US$ 1,61."


def test_a_report_sentence_about_its_own_making_is_found_and_dropped():
    """85: GLM-flash ignored the prompt rule in all three versions of SR-008."""
    text = (
        "Esta rodada recuperou as fontes. O retorno no 8º dia pesa mais. "
        "Como no rascunho anterior, nada muda. A revisão de código é útil."
    )
    assert backstage_remarks(text) == [
        "Esta rodada recuperou as fontes.",
        "Como no rascunho anterior, nada muda.",
    ]
    assert drop_backstage(text) == "O retorno no 8º dia pesa mais. A revisão de código é útil."


async def test_the_analyst_rewrites_backstage_remarks_and_drops_what_stays(factory: Factory):
    from loompa.agents.analyst import AnalystAgent
    from loompa.engine.state import StoryState

    def script(model: str, messages: list, tools: Any) -> Any:
        return json.dumps(
            {"texts": {"summary": "O retorno pesa mais.", "finding_0": "A rodada anterior viu X."}}
        )

    ctx = make_ctx(factory, script)
    report = {
        "summary": "Esta rodada confirmou: o retorno pesa mais.",
        "recommendation": "Medir o 8º dia.",
        "findings": [{"text": "Na versão anterior, a rodada anterior viu X.", "sources": []}],
    }
    out = await AnalystAgent(ctx).without_backstage(StoryState(story_id="SR-1", title="t"), report)
    assert out["summary"] == "O retorno pesa mais."
    assert out["findings"] == []  # the rewrite kept the remark and nothing else was left
    assert out["recommendation"] == "Medir o 8º dia."
    await ctx.aclose()


async def test_a_brainstorm_question_holds_its_card_until_the_answer(factory: Factory):
    """86: "only return or also abandonment?" reached the inbox after SR-008 had started."""
    from loompa.agents import MasterAgent
    from loompa.comms import FounderAnswer
    from loompa.dependencies import held_for_answer
    from loompa.engine.scheduler import Scheduler, load_state

    script = turn_script(
        {
            "reply": "Anotei.",
            "ops": [add("Retorno depois do 7º dia", priority=2)],
            "questions": ["Só retorno ou também abandono?"],
        }
    )
    ctx = make_ctx(factory, script)
    await MasterAgent(ctx).meeting("mecânicas de retorno")
    [asked] = [m for m in ctx.store.list_messages(factory.slug) if m.kind == MessageKind.DECISION]
    assert asked.story_id == "SF-001" and "esperam a sua resposta" in asked.context
    assert asked.executive_audit() == [] and held_for_answer(ctx.store, "SF-001")

    await Scheduler(ctx)._apply_answer(
        asked.id, FounderAnswer(option_key="answer", text="Também abandono")
    )
    assert not held_for_answer(ctx.store, "SF-001")
    notes = load_state(ctx, "SF-001").founder_notes
    assert any("Também abandono" in n and "abandono?" in n for n in notes)
    await ctx.aclose()


def test_an_interrupted_task_goes_on_from_what_it_left(factory: Factory, monkeypatch):
    """90: each panel restart threw away the dev task in flight (4 and 13 minutes of S-080)."""
    from loompa.agents.worker import WorkerAgent
    from loompa.engine.state import StoryState

    ctx = make_ctx(factory)
    worker, state = WorkerAgent(ctx), StoryState(story_id="S-080", title="t")
    monkeypatch.setattr(ctx.worktrees, "diff_working", lambda wt, max_chars=0: "")
    assert worker._leftover(state, None, 2) == ""
    left = _file("src/casca.js", 3) + _file("tests/casca.test.js", 2)
    monkeypatch.setattr(ctx.worktrees, "diff_working", lambda wt, max_chars=0: left)
    note = worker._leftover(state, None, 2)
    assert (
        "interrupted run" in note and "- src/casca.js" in note and "- tests/casca.test.js" in note
    )


def test_a_setup_can_act_on_the_page():
    """84: SF-024's approved screen showed a day picked in the field; storage and clock alone
    never reach it."""
    from loompa.design import screen_setup

    setup = screen_setup(
        {
            "actions": [
                {"do": "fill", "selector": "#dia", "value": "2026-10-18"},
                {"do": "click", "selector": "button.ver"},
                {"do": "hover", "selector": "x"},
                {"do": "click"},
            ]
        }
    )
    assert setup == {
        "actions": [
            {"do": "fill", "selector": "#dia", "value": "2026-10-18"},
            {"do": "click", "selector": "button.ver", "value": ""},
        ]
    }
