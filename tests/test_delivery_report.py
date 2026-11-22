"""The delivery report (Founder, 29/10): measured facts, the reservations explained, and the
reservations settled by one Worker round before the founder is asked."""

from __future__ import annotations

import pytest

from loompa.comms import compose_delivery_message
from loompa.delivery_report import facts, fixable, is_vision, open_findings, render
from loompa.engine.state import QAVerdict, StoryState
from test_engine import factory, make_ctx  # noqa: F401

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


def test_a_long_report_keeps_the_advice_and_a_serious_finding_where_the_founder_reads_them(
    factory,  # noqa: F811
):
    """SF-059 (SP-039): the report was cut at 1200 characters in the inbox; the reviewer's high
    finding and the Deployer's "do not accept as it is" were past the cut, and the founder
    approved a change to the game's first visit."""
    state = _state()
    state.qa_verdict = QAVerdict.WAIVED
    serious = {"id": "ARCH-1", "severity": "high", "text": "o início do jogo pula a escolha do ovo"}
    state.qa_findings = [CODE, serious]
    written = {"done": "Festa desenhada. " * 80, "advice": "hold", "advice_why": "Mudou o início."}
    out = render(state, written)
    assert out.index("Não recomendo aceitar assim") < out.index("O que foi feito")
    assert "Grave: o início do jogo pula a escolha do ovo" in out  # listed by code, no caveats
    assert "risco que só você pode aceitar" in out
    msg = compose_delivery_message(
        factory="f", story_id="SF-1", story_title="t", summary="ok " * 300, report=out + "!" * 1500
    )
    kept = make_ctx(factory, dry_run=True).inbox(msg)
    assert "Não recomendo aceitar assim" in kept.context and "Grave:" in kept.context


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
    # a session over the factory's recurrent symptoms at a sprint's close has no story: the bar
    # shows it with what it reads (tamagotchi SP-037, 02/11: 25 minutes with nothing on screen)
    store.emit(
        "f", "wonka.started", sprint_id="SP-037", symptoms=["Conversa enxugada"], cost_before=0
    )
    got = activity_of(store, "f", datetime.now(UTC))
    (session,) = [e for e in got["running"] if not e["story_id"]]
    assert session["sprint_id"] == "SP-037" and session["symptoms"] == ["Conversa enxugada"]
    store.emit("f", "wonka.finished", sprint_id="SP-037", verdict="normal", causes=0)
    got = activity_of(store, "f", datetime.now(UTC))
    assert not [e for e in got["running"] if not e["story_id"]]
    assert [e["sprint_id"] for e in got["finished"] if not e["story_id"]] == ["SP-037"]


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
    import subprocess
    from pathlib import Path

    from loompa.agents.wonka import loompa_commits

    assert loompa_commits("") == ""
    root = Path(__file__).resolve().parents[1]
    head = subprocess.run(
        ["git", "log", "-2", "--format=%h %cI"], cwd=root, capture_output=True, text=True
    ).stdout.split("\n")
    if len(head) < 2 or not head[1]:
        return  # Loompa is not a git checkout here
    # the commits after a stop are listed: the latest one after the one before it (a fixed sha
    # fell out of the list once enough commits came after it, 02/11)
    sha, since = head[0].split()[0], head[1].split()[1]
    assert sha in loompa_commits(since)


def test_the_red_base_names_every_kind_of_story_merged():
    """29/10: `merged` came out empty after SF-036B's merge: only S- ids were read."""
    from loompa.engine.line import _STORY_IN_SUBJECT

    for subject, sid in (
        ("feat(sf-036b): x", "SF-036B"),
        ("fix(sb-014): y", "SB-014"),
        ("feat(s-091): z", "S-091"),
    ):
        assert _STORY_IN_SUBJECT.match(subject).group(1).upper() == sid
    assert _STORY_IN_SUBJECT.match("merge: main na história") is None


def test_the_wonka_bar_opens_a_session_s_steps_and_conclusions():
    """Plan, Wonka flow §4: the details show what it read, each step and what it concluded."""
    from loompa.store import Store
    from loompa.wonka_activity import details

    store = Store(":memory:")
    store.emit("f", "wonka.started", sprint_id="SP-9", symptoms=["Tarefa lenta"], live="wonka:SP-9")
    (start,) = store.events_of_type("f", "wonka.started")
    store.emit("f", "tool.call", agent="Wonka", tool="read_file", path="engine/graph.py", ok=True)
    store.emit("f", "tool.call", agent="Worker", story_id="S-1", tool="run_tests", ok=True)
    store.emit("f", "llm.call", agent="Wonka", model="openrouter/mimo", output_tokens=900)
    got = details(store, "f", start["id"])
    assert got["state"] == "running" and got["live"] == "wonka:SP-9"
    assert [(s["kind"], s.get("target") or s.get("model")) for s in got["steps"]] == [
        ("tool", "engine/graph.py"),
        ("call", "mimo"),
    ]
    store.emit(
        "f",
        "wonka.finished",
        sprint_id="SP-9",
        verdict="factory",
        summary="Um defeito.",
        items=[{"symptom": "Tarefa lenta", "verdict": "factory", "why": "w", "cause": "c"}],
    )
    (end,) = store.events_of_type("f", "wonka.finished")
    got = details(store, "f", end["id"])  # the bar keeps the end's id
    assert got["state"] == "finished" and got["conclusion"]["summary"] == "Um defeito."
    assert got["conclusion"]["items"][0]["cause"] == "c"


async def test_the_report_reads_the_criteria_the_spec_and_the_founders_guidance(factory):  # noqa: F811
    """S-001, finding 343: with only the measured facts, SF-005's report said the choice is kept
    between visits against its spec, SF-007's that a control it did not build was there, and
    SF-004's left the founder's answer out."""
    import json

    from loompa.agents.deployer import DeployerAgent
    from loompa.engine import load_state
    from loompa.speckit.artifacts import story_dir
    from test_engine import make_ctx, seed_story

    seen: list[str] = []

    def script(model, messages, tools):
        seen.append(messages[-1].content)
        return json.dumps({"done": "x", "advice": "accept"})

    ctx = make_ctx(factory, script)
    state = load_state(ctx, seed_story(ctx, "Como ouvir"))
    state.acceptance = ["Ao abrir de novo, o modo volta a Todos"]
    state.founder_notes = ["Não precisa do registro da decisão."]
    spec = story_dir(ctx.root, state.story_id).spec
    spec.parent.mkdir(parents=True, exist_ok=True)
    spec.write_text("## Out of scope\n- Guardar a escolha entre visitas\n", encoding="utf-8")
    assert await DeployerAgent(ctx).report(state, "", []) == {"done": "x", "advice": "accept"}
    sent = seen[-1]
    assert "- Ao abrir de novo, o modo volta a Todos" in sent
    assert "Guardar a escolha entre visitas" in sent
    assert "Guidance from the founder" in sent and "Não precisa do registro" in sent
    await ctx.aclose()


def test_the_report_never_says_more_tasks_done_than_planned():
    """SP-037, finding 240: "3 de 2 tarefas"."""
    from loompa.delivery_report import task_count

    state = StoryState(story_id="S-1", title="t", tasks_total=2, tasks_done=[1, 2, 2, 3])
    assert task_count(state) == (3, 3)
    assert "3 de 3 tarefas do plano concluídas" in render(state, None)
