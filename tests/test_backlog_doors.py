"""The backlog's doors (ADR-0017): nothing enters unread by the Product Owner, nothing is
dispatched outside a Sprint Meeting, and the founder's order wins. No network."""

from __future__ import annotations

import json
from typing import Any

import pytest

from loompa.agents import Conversations, KaizenAgent, MasterAgent, ProductOwnerAgent
from loompa.agents.dryrun import dry_run_script, role_of
from loompa.backlog import TOP, TRIAGE_KEY
from loompa.cli.main import app
from loompa.conversations import ConversationError, ConversationKind, ConversationStatus
from loompa.engine import Stage, StoryState
from loompa.engine.graph import node_intake
from loompa.factory import Factory
from loompa.llm import Message
from loompa.sprints import SprintBoard
from test_chat import init_factory, runner
from test_dashboard import client  # noqa: F401
from test_engine import factory, make_ctx  # noqa: F401

BASE = "/api/factories/demo-hq"


def order(ctx) -> list[str]:
    return [r["id"] for r in ctx.store.list_stories(ctx.slug, stage=Stage.BACKLOG)]


def events(ctx, type_: str) -> list[dict]:
    return [e for e in ctx.store.events_since(0, limit=5000) if e["type"] == type_]


MEETING = "hosting a Sprint Meeting with the founder"  # the Product Owner's turn (ADR-0062)


def po_answers(**by_marker: Any):
    """A provider script: the Product Owner's calls whose system prompt holds a marker get the
    JSON (or the callable's result, or raise when it is an exception); the rest as in dry-run."""
    seen: dict[str, list[list[Message]]] = {k: [] for k in by_marker}

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        for marker, answer in by_marker.items():
            if role_of(messages) == "product_owner" and marker in messages[0].content:
                seen[marker].append(messages)
                if isinstance(answer, Exception):
                    raise answer
                return json.dumps(answer(messages) if callable(answer) else answer)
        return dry_run_script(model, messages, tools)

    script.seen = seen  # type: ignore[attr-defined]
    return script


def urgent_architect(then: Any):
    """The Architect reads each finding in the code and confirms it jumps the queue (plan 20.12);
    every other call goes to `then`, as it was scripted."""

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if role_of(messages) == "architect" and "## Finding to judge" in messages[-1].content:
            return json.dumps({"urgent": True, "reason": "usuário encontra", "needed_by": ""})
        return then(model, messages, tools)

    script.seen = then.seen  # type: ignore[attr-defined]
    return script


# ------------------------------------------------------------------------------ order


def test_a_new_card_is_slotted_without_moving_anyone_else(factory: Factory):
    ctx = make_ctx(factory)
    po = ProductOwnerAgent(ctx)
    a, b, c = (po.add_item(t, priority=300).story_id for t in ("A", "B", "C"))  # a tie
    new = po.add_item("Novo", priority=300, after=a).story_id
    assert order(ctx) == [a, new, b, c]  # ties broke where they had to, nobody else moved
    top = po.add_item("Urgente", priority=500, after=TOP).story_id
    assert order(ctx) == [top, a, new, b, c]
    last = po.add_item("Por último", priority=1, after=c).story_id
    assert order(ctx)[-1] == last
    po.add_item("Sem lugar", priority=999, after="S-404")  # an unknown reference: number only
    assert order(ctx)[-1] == "SF-007"
    assert events(ctx, "backlog.placed")
    ctx.close()


def test_a_crowded_bottom_is_spread_instead_of_overflowing(factory: Factory):
    ctx = make_ctx(factory)
    po = ProductOwnerAgent(ctx)
    a = po.add_item("A", priority=998).story_id
    b = po.add_item("B", priority=999).story_id
    new = po.add_item("Novo", priority=999, after=a).story_id
    assert order(ctx) == [a, new, b]
    assert all(r["priority"] <= 999 for r in ctx.store.list_stories(ctx.slug))
    ctx.close()


def test_dragging_pins_the_card_and_ranking_never_moves_or_passes_it(factory: Factory):
    ctx = make_ctx(factory)
    po = ProductOwnerAgent(ctx)
    ids = [po.add_item(t).story_id for t in "ABCDE"]
    a, b, c, d, e = ids
    po.reorder([a, c, b, d, e], dragged=c)  # the founder put C second
    assert ctx.store.get_story(c)["priority_pinned"] == 1
    assert ctx.store.get_story(a)["priority_pinned"] == 0
    # the Product Owner wants E, D first: they cannot pass C, so they lead their own segment
    moved = po.backlog.rerank([e, d, c, b, a])
    assert order(ctx) == [a, c, e, d, b] and set(moved) == {e, b}  # D kept its slot
    # a card the ranking left out keeps its place
    po.backlog.rerank([b, e])
    assert order(ctx) == [a, c, b, d, e]
    po.unpin(c)
    po.backlog.rerank([e, d, c, b, a])
    assert order(ctx) == [e, d, c, b, a]
    assert events(ctx, "backlog.pinned") and events(ctx, "backlog.reranked")
    ctx.close()


async def test_a_meeting_can_release_a_pinned_card_and_closes_with_a_ranking(factory: Factory):
    def rank(messages: list[Message]) -> dict:
        assert "pinned" not in messages[-1].content  # released before the ranking ran
        return {"order": ["SF-003", "SF-002", "SF-001"], "notes": "ok"}

    def turn(model: str, messages: list[Message], tools: Any) -> Any:
        if role_of(messages) == "product_owner" and MEETING in messages[0].content:
            return json.dumps(
                {"reply": "Soltei.", "ops": [{"op": "update", "ref": "SF-002", "pinned": False}]}
            )
        return script(model, messages, tools)

    script = po_answers(**{"rank the backlog": rank})
    ctx = make_ctx(factory, turn)
    po = ProductOwnerAgent(ctx)
    ids = [po.add_item(t).story_id for t in ("Um", "Dois", "Três")]
    po.reorder(ids, dragged="SF-002")
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.MEETING)
    await chats.say(conv.id, "pode soltar o SF-002")
    assert chats.board.require(conv.id).draft.find("SF-002").unpin
    await chats.commit(conv.id)
    assert ctx.store.get_story("SF-002")["priority_pinned"] == 0
    assert order(ctx) == ["SF-003", "SF-002", "SF-001"]  # the closing ranking (plan 10.5)
    assert len(script.seen["rank the backlog"]) == 1
    await ctx.aclose()


# ------------------------------------------------------------------------- Kaizen (10.1)


async def test_kaizen_findings_are_read_by_the_product_owner_before_they_become_cards(
    factory: Factory,
):
    def triage(messages: list[Message]) -> dict:
        user = messages[-1].content
        assert "- F1 · Bug colateral · " in user and "SF-001" in user  # the backlog is in view
        return {
            "findings": [
                {
                    "key": "F1",
                    "duplicate_of": "",
                    "title": "Total do mês ignora estornos em cli.py",
                    "description": "O comando `total` soma estornos como gastos.",
                    "kind": "bugfix",
                    "after": "top",
                },
                {"key": "F2", "duplicate_of": "SF-001", "title": "", "description": ""},
                {"key": "F3", "duplicate_of": "", "after": "F1"},
            ]
        }

    script = urgent_architect(po_answers(**{"Triage the findings": triage}))
    ctx = make_ctx(factory, script)
    po = ProductOwnerAgent(ctx)
    po.add_item("Limpar arquivos temporários do relatório", priority=300)  # SF-001
    po.add_item("Exportar CSV", priority=200)  # SF-002
    state = StoryState(story_id="SF-009", title="Relatório mensal")
    created = await KaizenAgent(ctx).capture(
        state,
        items=[
            {"kind": "bug", "title": "estorno somado", "detail": "cli.py linha 40"},
            {"kind": "bug", "title": "tmp_relatorio.csv fica na raiz", "detail": "..."},
            {"kind": "bug", "title": "Cache do relatório", "detail": "lento"},
        ],
    )
    assert len(script.seen["Triage the findings"]) == 1  # one call for the whole capture
    f1, f2, f3 = created
    assert f2 == "SF-001" and f1 != f3  # covered by meaning: no second card
    row = ctx.store.get_story(f1)
    assert row["title"] == "[Bug colateral] Total do mês ignora estornos em cli.py"
    assert "Descoberto durante SF-009" in row["description"]
    st = StoryState.from_row(row)
    assert st.kind.value == "bugfix" and st.extra[TRIAGE_KEY]["rewritten"] is True
    assert st.extra[TRIAGE_KEY]["original"].startswith("estorno somado")
    assert order(ctx)[:2] == [f1, f3]  # slotted first, the related finding right after it
    assert {e["payload"]["created_story_id"] for e in events(ctx, "kaizen.learning")} == {
        f1,
        f2,
        f3,
    }
    assert state.finding_cards == [f1, "SF-001", f3]
    await ctx.aclose()


async def test_findings_go_in_as_written_when_the_product_owner_is_unavailable(factory: Factory):
    script = urgent_architect(po_answers(**{"Triage the findings": RuntimeError("fora do ar")}))
    ctx = make_ctx(factory, script)
    state = StoryState(story_id="SF-009", title="Relatório")
    [sid] = await KaizenAgent(ctx).capture(
        state, items=[{"kind": "bug", "title": "estorno somado", "detail": "x"}]
    )
    row = ctx.store.get_story(sid)
    assert row["title"] == "[Bug colateral] estorno somado" and row["priority"] == 250
    assert StoryState.from_row(row).extra[TRIAGE_KEY]["reviewed"] is False
    assert events(ctx, "backlog.triage_unavailable")
    await ctx.aclose()


async def test_a_finding_the_story_already_filed_is_folded_in(factory: Factory):
    """tamagotchi S-048 (plan 12.2): four tasks reported the same stale comment; the Product
    Owner pointed each at S-051, yet every round wrote another learning and paid a triage."""
    script = urgent_architect(
        po_answers(**{"Triage the findings": {"findings": [{"key": "F1", "duplicate_of": "SF-002"}]}})
    )
    ctx = make_ctx(factory, script)
    po = ProductOwnerAgent(ctx)
    po.add_item("Exportar CSV", priority=200)  # SF-001
    state = StoryState(story_id="SF-009", title="Relatório")
    # high severity, not a bug: the card keeps its feature id (SF-), as the test has always read
    first = {"kind": "tech_debt", "severity": "high", "title": "Comentário obsoleto em a.test.js", "detail": "x"}
    [card] = await KaizenAgent(ctx).capture(state, items=[first])
    assert card == "SF-002"
    learned = len(ctx.store.list_learnings())
    same = {"kind": "tech_debt", "severity": "high", "title": "comentário  obsoleto em a.test.js", "detail": "y"}
    reworded = {"kind": "tech_debt", "severity": "high", "title": "Comentário velho em a.test.js", "detail": "z"}
    created = await KaizenAgent(ctx).capture(state, items=[same])
    assert created == ["SF-002"] and len(script.seen["Triage the findings"]) == 1  # no call
    # reworded, it is still the card this story filed: folded in code, no call either
    # (tamagotchi S-078, 13/10: four wordings of one bug, four urgent judgements)
    created = await KaizenAgent(ctx).capture(state, items=[reworded])
    assert created == ["SF-002"] and len(script.seen["Triage the findings"]) == 1
    assert len(ctx.store.list_learnings()) == learned  # no second learning
    assert ctx.factory.paths.learnings.read_text(encoding="utf-8").count("(card SF-002)") == 1
    assert [e["payload"].get("repeat") for e in events(ctx, "backlog.duplicate")] == [True, True]
    assert same.get("_captured") and reworded.get("_captured")
    assert state.finding_cards == ["SF-002"]
    await ctx.aclose()


# ---------------------------------------------------------------------- quick story (10.6)


async def test_an_approved_quick_story_is_filed_as_the_product_owner_wrote_it(factory: Factory):
    def triage(messages: list[Message]) -> dict:
        assert "## Founder's request\ntotal errado\no mês de março soma duas vezes" in (
            messages[-1].content
        )
        return {
            "admit": True,
            "reason": "Assumi que é o comando de total mensal.",
            "title": "Corrigir o total mensal que soma março duas vezes",
            "description": "O total do mês de março conta cada gasto duas vezes.",
            "kind": "bugfix",
            "epic": "",
            "after": "SF-001",
        }

    ctx = make_ctx(factory, po_answers(**{"Triage the founder's request": triage}))
    po = ProductOwnerAgent(ctx)
    po.add_item("Primeiro", priority=100)
    po.add_item("Segundo", priority=200)
    out = await Conversations(ctx).quick_story("total errado", "o mês de março soma duas vezes")
    assert out.story_id == "SB-001" and out.conversation is None
    row = ctx.store.get_story("SB-001")
    st = StoryState.from_row(row)
    assert row["title"] == "Corrigir o total mensal que soma março duas vezes"
    assert st.kind.value == "bugfix"
    # the founder's own words travel with the card: the spec review traces criteria to them
    assert st.founder_notes == ["total errado\no mês de março soma duas vezes"]
    assert st.extra[TRIAGE_KEY]["rewritten"] is True
    assert st.extra[TRIAGE_KEY]["original"] == "total errado\no mês de março soma duas vezes"
    assert order(ctx) == ["SF-001", "SB-001", "SF-002"]  # slotted; the others kept their order
    # intake keeps the kind the Product Owner gave the card
    po.admit("SB-001")
    state = await node_intake(ctx, StoryState.from_row(ctx.store.get_story("SB-001")))
    assert state.kind.value == "bugfix"
    await ctx.aclose()


async def test_a_refused_quick_story_opens_a_review_and_the_founder_can_clarify(factory: Factory):
    answers = iter(
        [
            {
                "admit": False,
                "reason_code": "vague",
                "reason": "Não sei qual relatório.",
                "title": "Melhorar o relatório",
                "description": "melhorar o relatório",
                "kind": "feature",
                "after": "",
            },
            {
                "admit": True,
                "title": "Mostrar a média diária no relatório mensal",
                "description": "O relatório mensal mostra a média de gasto por dia.",
                "kind": "feature",
                "after": "top",
            },
        ]
    )
    script = po_answers(**{"Triage the founder's request": lambda _m: next(answers)})
    ctx = make_ctx(factory, script)
    chats = Conversations(ctx)
    out = await chats.quick_story("melhorar o relatório")
    assert out.story_id is None and ctx.store.list_stories(ctx.slug) == []  # nothing written
    conv = out.conversation
    assert conv.kind == ConversationKind.REVIEW and conv.open
    assert [t.who for t in conv.turns] == ["founder", "agent"]
    assert "vago demais" in conv.turns[1].text and "Não sei qual relatório." in conv.turns[1].text
    with pytest.raises(ConversationError, match="ainda não aprovou"):
        await chats.commit(conv.id)
    turn = await chats.say(conv.id, "o mensal: quero ver a média por dia")
    assert not turn.failed
    second = script.seen["Triage the founder's request"][1][-1].content
    assert "## Conversation since" in second and "média por dia" in second
    conv = chats.board.require(conv.id, open_only=False)
    assert conv.status == ConversationStatus.COMMITTED and conv.result["created"] == ["SF-001"]
    st = StoryState.from_row(ctx.store.get_story("SF-001"))
    assert st.title == "Mostrar a média diária no relatório mensal"
    assert st.founder_notes == ["melhorar o relatório", "o mensal: quero ver a média por dia"]
    assert "forced" not in st.extra[TRIAGE_KEY]
    await ctx.aclose()


async def test_the_founder_has_the_last_word_and_the_objection_stays_on_the_card(
    factory: Factory,
):
    refusal = {
        "admit": False,
        "reason_code": "contradicts",
        "reason": "A constituição pede só CLI, sem interface web.",
        "title": "Criar uma interface web",
        "description": "Uma página web para lançar gastos.",
        "kind": "feature",
        "after": "",
    }
    ctx = make_ctx(factory, po_answers(**{"Triage the founder's request": refusal}))
    chats = Conversations(ctx)
    conv = (await chats.quick_story("interface web para lançar gastos")).conversation
    with pytest.raises(ConversationError, match="diga ao Product Owner por que"):
        await chats.commit(conv.id, force=True)  # insisting means saying why
    await chats.say(conv.id, "Mudei de ideia sobre a constituição; quero a web.")
    assert chats.board.require(conv.id).open  # the Product Owner kept its refusal
    result = await chats.commit(conv.id, force=True)
    assert result.created == ["SF-001"]
    st = StoryState.from_row(ctx.store.get_story("SF-001"))
    record = st.extra[TRIAGE_KEY]
    assert record["forced"] is True and record["objection"] == refusal["reason"]
    assert st.title == "Criar uma interface web"  # classified by the Product Owner all the same
    conv = chats.board.require(conv.id, open_only=False)
    assert "objeção ficou registrada" in conv.turns[-1].text
    await ctx.aclose()


async def test_a_quick_story_with_an_open_title_is_a_duplicate_to_talk_about(factory: Factory):
    ctx = make_ctx(factory)
    ProductOwnerAgent(ctx).add_item("Exportar CSV")
    out = await Conversations(ctx).quick_story("exportar csv")
    assert out.story_id is None and out.triage.reason_code == "duplicate"
    assert out.triage.duplicate_of == "SF-001" and "SF-001" in out.conversation.turns[-1].text
    assert len(ctx.store.list_stories(ctx.slug)) == 1
    with pytest.raises(ConversationError):
        Conversations(ctx).open(ConversationKind.REVIEW)  # only born from a quick story
    await ctx.aclose()


async def test_a_quick_story_is_filed_as_written_when_the_product_owner_is_down(factory: Factory):
    ctx = make_ctx(factory, po_answers(**{"Triage the founder's request": RuntimeError("x")}))
    out = await Conversations(ctx).quick_story("Exportar PDF", "do mês")
    row = ctx.store.get_story(out.story_id)
    assert row["title"] == "Exportar PDF" and row["description"] == "do mês"
    assert StoryState.from_row(row).extra[TRIAGE_KEY]["reviewed"] is False
    await ctx.aclose()


def test_quick_story_over_the_api(client):
    r = client.post(f"{BASE}/stories", json={"title": "Exportar CSV"})
    body = r.json()
    assert body["status"] == "created" and body["id"] == "SF-001"
    assert body["story"]["title"] == "Exportar CSV" and body["triage"]["admit"] is True
    r = client.post(f"{BASE}/stories", json={"title": "exportar csv!"})
    body = r.json()
    assert body["status"] == "refused" and body["id"] is None
    cid = body["conversation"]["id"]
    assert body["conversation"]["kind"] == "review" and body["triage"]["duplicate_of"] == "SF-001"
    ov = client.get(f"{BASE}/overview").json()
    assert [c["id"] for c in ov["conversations"]] == [cid]
    r = client.post(f"{BASE}/conversations/{cid}/draft", json={"ops": []})
    assert r.status_code == 409  # a review changes through the conversation only
    r = client.post(f"{BASE}/conversations/{cid}/commit", json={"force": True})
    assert r.status_code == 409 and "por que" in r.json()["detail"]
    assert client.post(f"{BASE}/conversations/{cid}/discard").status_code == 200
    assert client.post(f"{BASE}/conversations", json={"kind": "review"}).status_code == 409
    assert client.post(f"{BASE}/stories", json={"title": "  "}).status_code == 409


def test_unpin_and_drag_over_the_api(client):
    ids = [client.post(f"{BASE}/stories", json={"title": t}).json()["id"] for t in "ABC"]
    client.post(f"{BASE}/backlog/order", json={"story_ids": ids[::-1], "dragged": ids[2]})
    cards = client.get(f"{BASE}/overview").json()["columns"][0]["stories"]
    assert [(c["id"], c["priority_pinned"]) for c in cards] == [
        (ids[2], True),
        (ids[1], False),
        (ids[0], False),
    ]
    assert client.post(f"{BASE}/stories/{ids[2]}/unpin").json()["priority_pinned"] is False
    assert client.post(f"{BASE}/stories/S-404/unpin").status_code == 404


def test_story_add_from_the_terminal(git_repo, hub, monkeypatch):
    init_factory(git_repo, monkeypatch)
    r = runner.invoke(app, ["story", "add", "Exportar", "CSV", "--dry-run"])
    assert r.exit_code == 0 and "SF-001 gravada pelo Product Owner" in r.stdout, r.stdout
    r = runner.invoke(app, ["story", "add", "Exportar CSV", "--dry-run"])
    assert r.exit_code == 0 and "não gravou" in r.stdout and "chat resume C-001" in r.stdout
    r = runner.invoke(app, ["chat", "resume", "C-001", "--dry-run"], input="/gravar\n")
    assert "por que o card deve entrar" in r.stdout


# ------------------------------------------------------------------- sprint meeting (10.2)


async def test_a_meeting_opens_with_the_state_of_the_project(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    po = ProductOwnerAgent(ctx)
    po.admit(po.add_item("Em andamento").story_id)
    po.add_item("[Débito técnico] x", origin="kaizen")
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.MEETING)
    text = await chats.brief(conv.id)
    assert "1 história em andamento" in text and "1 card, 1 achados pela própria fábrica" in text
    conv = chats.board.require(conv.id)
    # ADR-0062: the Product Manager opens with the product, the Product Owner with the work
    assert [t.name for t in conv.turns] == ["Product Manager Loompa", "Product Owner Loompa"]
    assert conv.turns[0].text.startswith("Status do produto")
    assert "1 achado da fábrica espera um sprint" in conv.turns[0].text
    assert events(ctx, "meeting.briefed")
    await ctx.aclose()


async def test_the_briefing_calls_no_model(factory: Factory):
    def script(model: str, messages: list[Message], tools: Any) -> Any:
        raise AssertionError("the briefing is worded in code")

    ctx = make_ctx(factory, script)
    ProductOwnerAgent(ctx).add_item("Relatório")
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.MEETING)
    text = await chats.brief(conv.id)
    assert "Primeiros da fila:\n• SF-001 · Relatório" in text
    assert "peça a minha proposta para o próximo sprint" in text
    await ctx.aclose()


async def test_the_product_owner_proposes_from_the_backlog_with_an_empty_draft(factory: Factory):
    """tamagotchi: the founder asked for the proposal right after the briefing and the host
    said it would call the Product Owner, but an empty draft never reached it."""

    def master(model: str, messages: list[Message], tools: Any) -> Any:
        if role_of(messages) == "product_owner" and MEETING in messages[0].content:
            return json.dumps({"reply": "Vou preparar a proposta.", "ops": [], "propose": True})
        return script(model, messages, tools)

    script = po_answers(
        **{
            "Propose the sprint": {
                "reply": "Proponho o relatório.",
                "picks": [{"ref": "SF-001", "in_sprint": True, "priority": 1}],
            }
        }
    )
    ctx = make_ctx(factory, master)
    ProductOwnerAgent(ctx).add_item("Relatório")
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.MEETING)
    assert not conv.draft.items
    await chats.say(conv.id, "Qual a proposta do PO?")
    conv = chats.board.require(conv.id)
    assert conv.draft.proposal is not None
    assert [(i.key, i.in_sprint) for i in conv.draft.items] == [("SF-001", True)]
    await ctx.aclose()


async def test_the_meeting_hands_the_sprint_to_the_product_owners_proposal(factory: Factory):
    def master(model: str, messages: list[Message], tools: Any) -> Any:
        if role_of(messages) == "product_owner" and MEETING in messages[0].content:
            return json.dumps(
                {
                    "reply": "Vou preparar a proposta.",
                    "ops": [
                        {"op": "update", "ref": "SF-002", "in_sprint": True},
                        {"op": "update", "ref": "SF-003", "in_sprint": True},
                    ],
                    "propose": True,
                }
            )
        return script(model, messages, tools)

    script = po_answers(
        **{
            "Propose the sprint": {
                "reply": "Proponho o login e o relatório antigo; o tema escuro fica para depois.",
                "picks": [
                    {"ref": "SF-002", "in_sprint": True, "priority": 1, "note": "Vem primeiro."},
                    {"ref": "SF-003", "in_sprint": False, "note": "Não serve à meta."},
                    {"ref": "SF-001", "in_sprint": True, "priority": 2, "note": "Usa o login."},
                    {"ref": "S-404", "in_sprint": True},
                ],
            }
        }
    )
    ctx = make_ctx(factory, master)
    po = ProductOwnerAgent(ctx)
    for title in ("Relatório antigo", "Login", "Tema escuro"):
        po.add_item(title)
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.MEETING)
    await chats.say(conv.id, "Quero login e tema escuro; pode montar o sprint")
    conv = chats.board.require(conv.id)
    assert [t.name for t in conv.turns[-2:]] == ["Product Owner Loompa", "Product Owner Loompa"]
    assert [(i.key, i.in_sprint, i.priority) for i in conv.draft.items] == [
        ("SF-002", True, 1),
        ("SF-003", False, 3),
        ("SF-001", True, 2),
    ]
    assert conv.draft.items[2].note == "Usa o login."
    assert conv.draft.proposal.keys == ["SF-002", "SF-003", "SF-001"]
    assert conv.draft.proposal.reviewed
    proposal_messages = script.seen["Propose the sprint"][0][-1].content
    assert "## Current draft" in proposal_messages and "Quero login" in proposal_messages
    # the founder adjusts: fine. A card the proposal never saw: a new proposal first
    chats.edit(conv.id, [{"op": "update", "ref": "SF-003", "in_sprint": True}])
    chats.edit(
        conv.id,
        [{"op": "add", "title": "Card de última hora", "parent": "SF-001", "why": "base"}],
    )
    with pytest.raises(ConversationError, match="D1 entrou no rascunho depois da proposta"):
        await chats.commit(conv.id, start_sprint=True)
    chats.edit(conv.id, [{"op": "drop", "ref": "D1"}])
    result = await chats.commit(conv.id, start_sprint=True)
    sprint = SprintBoard(ctx.store, ctx.slug).get(result.sprint_id)
    assert sorted(sprint.story_ids) == ["SF-001", "SF-002", "SF-003"]
    await ctx.aclose()


async def test_a_proposal_that_fails_leaves_the_draft_and_says_so(factory: Factory):
    ctx = make_ctx(factory, po_answers(**{"Propose the sprint": RuntimeError("fora do ar")}))
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.MEETING)
    with pytest.raises(ConversationError, match="vazio"):
        await chats.propose(conv.id)
    ProductOwnerAgent(ctx).add_item("Login")
    turn = await chats.propose(conv.id)
    assert turn.failed and "Não consegui revisar" in turn.reply
    conv = chats.board.require(conv.id)
    assert conv.draft.proposal is not None and conv.draft.proposal.reviewed is False
    await ctx.aclose()


def test_the_inbox_never_plans_the_next_sprint(factory: Factory):
    """A finding joins only the running sprint; the next one is the Sprint Meeting's call."""
    ctx = make_ctx(factory, dry_run=True)
    po = ProductOwnerAgent(ctx)
    finding = po.add_item("[Débito técnico] limpar", origin="kaizen").story_id
    assert po.resolve_finding(finding, "sprint") is False  # no sprint running
    board = SprintBoard(ctx.store, ctx.slug)
    assert board.sprint_of(finding) is None and board.open_sprint() is None
    assert ctx.store.get_story(finding)["stage"] == Stage.BACKLOG
    ctx.close()


def test_the_cli_keeps_an_unreviewed_start(factory: Factory):
    """`loompa sprint start` (and automation, and `live` tests) still start without a meeting."""
    ctx = make_ctx(factory)
    ProductOwnerAgent(ctx).add_item("Login")
    assert MasterAgent(ctx).start_sprint().story_ids == ["SF-001"]
    ctx.close()


def deliver(ctx, story_id: str) -> None:
    state = StoryState.from_row(ctx.store.get_story(story_id))
    state.stage = Stage.DONE
    ctx.store.update_story(story_id, stage=Stage.DONE.value, state=state.model_dump(mode="json"))


async def test_a_meeting_sees_what_was_delivered_and_the_po_refuses_it_again(factory: Factory):
    """tamagotchi SP-005: the meeting saw only open cards and drafted again the care actions and
    the restart delivered an hour before, with needs the code does not have."""
    seen: list[str] = []

    def master(model: str, messages: list[Message], tools: Any) -> Any:
        if role_of(messages) == "product_owner" and MEETING in messages[0].content:
            seen.append(messages[-1].content)
            return json.dumps({"reply": "Isso já foi entregue no SF-001.", "ops": []})
        return script(model, messages, tools)

    script = po_answers(
        **{
            "Triage the founder's request": {
                "admit": False,
                "reason_code": "duplicate",
                "reason": "O SF-001 já entregou isso.",
                "duplicate_of": "SF-001",
                "title": "Alimentar o pet",
                "description": "Ação de alimentar.",
                "kind": "feature",
                "after": "",
            }
        }
    )
    ctx = make_ctx(factory, master)
    po = ProductOwnerAgent(ctx)
    sid = po.add_item(
        "Alimentar, dormir e brincar", "Ações de cuidado: recuperam fome, sono e humor."
    ).story_id
    po.add_item("Tela de opções")
    deliver(ctx, sid)
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.MEETING)
    await chats.say(conv.id, "Quero ações do jogador sobre o pet")
    assert "Already delivered" in seen[0]
    assert '- SF-001 · "Alimentar, dormir e brincar" — Ações de cuidado: recuperam fome' in seen[0]
    assert (
        "SF-002" in seen[0].split("Already delivered")[0]
    )  # the open card stays in the backlog part
    out = await chats.quick_story("alimentar o pet")
    assert out.story_id is None and out.triage.duplicate_of == "SF-001"  # a delivered id counts
    assert "Already delivered" in script.seen["Triage the founder's request"][0][-1].content
    await ctx.aclose()


async def test_a_finding_that_changes_nothing_in_the_product_is_not_filed(factory: Factory):
    """tamagotchi SP-005: read-only research left eight cards asking to run `npm test` and
    attach the output to a closing record."""
    script = po_answers(
        **{
            "Triage the findings": {
                "findings": [
                    {"key": "F1", "process_only": True},
                    {"key": "F2", "process_only": False, "title": "Testar o salvamento periódico"},
                ]
            }
        }
    )
    ctx = make_ctx(factory, urgent_architect(script))
    state = StoryState(story_id="S-027", title="Verificar a simulação")
    items = [
        {"kind": "bug", "title": "Rodar npm test e anexar a saída", "detail": "x"},
        {"kind": "bug", "title": "Salvamento sem teste", "detail": "y"},
    ]
    created = await KaizenAgent(ctx).capture(state, items=items)
    assert len(created) == 1 and len(ctx.store.list_stories(ctx.slug)) == 1
    [dropped] = events(ctx, "backlog.dropped")
    assert dropped["payload"]["reason"] == "process_only"
    assert all(item.get("_captured") for item in items)  # never offered again
    assert "só processo" in ctx.factory.paths.learnings.read_text(encoding="utf-8")
    await ctx.aclose()


async def test_a_reservation_or_a_finding_asking_for_records_is_never_a_card(
    factory: Factory,  # noqa: F811
):
    """ADR-0037 §8, tamagotchi SP-013: "Plano seguiu com ressalvas do Product Owner" became
    S-098, a product card asking to "criar os dois documentos em .loompa/decisions/" — the fix
    the factory can never deliver. Neither goes to the triage, and neither is filed."""
    script = po_answers(
        **{"Triage the findings": {"findings": [{"key": "F3", "process_only": False}]}}
    )
    ctx = make_ctx(factory, urgent_architect(script))
    state = StoryState(story_id="S-094", title="Consertar a versão principal")
    items = [
        {
            "kind": "opportunity",
            "title": "Plano seguiu com ressalvas do Product Owner",
            "detail": "x",
            "process": True,
        },
        {
            "kind": "opportunity",
            "title": "Registrar a decisão: criar os dois documentos em .loompa/decisions/",
            "detail": "y",
        },
        {"kind": "bug", "title": "O teste de cache lê um arquivo que não existe", "detail": "z"},
    ]
    created = await KaizenAgent(ctx).capture(state, items=items)
    assert len(created) == 1 and len(ctx.store.list_stories(ctx.slug)) == 1
    (asked,) = script.seen["Triage the findings"]
    assert "F1 · Bug colateral" in asked[-1].content and "criar os dois" not in asked[-1].content
    assert len(events(ctx, "backlog.dropped")) == 2
    assert all(item.get("_captured") for item in items)
    await ctx.aclose()


def test_a_rewrite_that_lost_the_bracket_of_its_label_is_not_labelled_twice():
    """tamagotchi S-100: "[Oportunidade] Oportunidade] tests/…"."""
    from loompa.agents.kaizen import without_label

    assert without_label("Oportunidade] tests/x.js: filtrar") == "tests/x.js: filtrar"
    assert without_label("[Oportunidade] [Bug] x") == "x"
    assert without_label("Fora] de contexto") == "Fora] de contexto"  # not a label: kept


async def test_the_po_judgment_beats_the_same_file_rule(factory: Factory):  # noqa: F811
    """13.6: S-060's "the game-over loop duplicates the drawing loop" (src/lcd_screen.js) was
    folded into S-059's import cycle in the same file, after the PO had said it was new."""
    script = po_answers(
        **{"Triage the findings": {"findings": [{"key": "F1", "duplicate_of": ""}]}}
    )
    ctx = make_ctx(factory, urgent_architect(script))
    po = ProductOwnerAgent(ctx)
    cycle = po.add_item(
        "[Oportunidade] Quebrar o ciclo de imports em src/lcd_screen.js", origin="kaizen"
    ).story_id
    state = StoryState(story_id="S-060", title="Fim de jogo")
    [card] = await KaizenAgent(ctx).capture(
        state,
        items=[
            {
                "kind": "bug",
                "title": "_pintarFimDeJogo duplica o laço",
                "detail": "src/lcd_screen.js",
            }
        ],
    )
    assert card != cycle
    # unread (the PO unavailable), the file rule still folds it in
    down = po_answers(**{"Triage the findings": RuntimeError("fora do ar")})
    ctx2 = make_ctx(factory, urgent_architect(down))
    [again] = await KaizenAgent(ctx2).capture(
        StoryState(story_id="S-061", title="x"),
        items=[{"kind": "bug", "title": "Outra coisa em src/lcd_screen.js", "detail": ""}],
    )
    assert again in (cycle, card)
    await ctx.aclose()
    await ctx2.aclose()


def test_an_uncited_idea_a_card_already_carries_is_not_carded_twice():
    """tamagotchi C-050 (14/10): the Product Owner carded an idea without citing its key, and
    code added the idea again as a card of its own, a duplicate."""
    from types import SimpleNamespace

    from loompa.agents.product_owner import _split
    from loompa.conversations import DraftItem

    ideas = [
        DraftItem(key="D1", title="Apelido do jogador exibido na tela"),
        DraftItem(key="D2", title="Página Como jogar em texto"),
    ]
    data = {
        "cards": [
            {"title": "Apelido do jogador exibido na tela", "description": "Bom dia, Ana",
             "kind": "feature", "ideas": []},
            {"title": "Relatório do D1", "description": "ler o número", "kind": "docs",
             "ideas": []},
        ]
    }  # fmt: skip
    split, held = _split(data, SimpleNamespace(items=ideas), {})
    titles = [c.title for c in split]
    assert titles.count("Apelido do jogador exibido na tela") == 1
    assert next(c for c in split if c.title.startswith("Apelido")).ideas == ["D1"]
    assert "Página Como jogar em texto" in titles  # an idea no card carries still enters
