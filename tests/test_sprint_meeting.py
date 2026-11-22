"""One sprint at a time, and a Sprint Meeting that adjusts the running sprint or assembles the
next one to wait for it (ADR-0018). No network."""

from __future__ import annotations

import json
from typing import Any

import pytest

from loompa.agents import Conversations, MasterAgent, ProductOwnerAgent
from loompa.agents.dryrun import dry_run_script, role_of
from loompa.comms import FounderAnswer
from loompa.conversations import ConversationError, ConversationKind, MeetingMode
from loompa.engine import Scheduler, Stage, load_state
from loompa.engine.lock import EngineLock
from loompa.factory import Factory
from loompa.llm import Message
from loompa.sprints import SprintBoard, SprintError, SprintStatus
from test_dashboard import client  # noqa: F401
from test_engine import factory, make_ctx  # noqa: F401

BASE = "/api/factories/demo-hq"


def running_sprint(ctx, *titles: str) -> list[str]:
    po = ProductOwnerAgent(ctx)
    ids = [po.add_item(t).story_id for t in titles]
    MasterAgent(ctx).start_sprint(ids)
    return ids


async def finish(ctx, sprint_id: str) -> None:
    for sid in SprintBoard(ctx.store, ctx.slug).get(sprint_id).story_ids:
        ctx.store.update_story(sid, stage=Stage.DONE.value)
    await MasterAgent(ctx).close_finished_sprints()


def master_says(*answers: dict[str, Any]):
    queue = list(answers)

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        # the Product Owner hosts the meeting, the running sprint's too (ADR-0062)
        if role_of(messages) == "product_owner" and (
            "hosting a Sprint Meeting with the founder" in messages[0].content
            or "review of the running sprint" in messages[0].content
        ):
            return json.dumps(queue.pop(0))
        return dry_run_script(model, messages, tools)

    return script


# ----------------------------------------------------------------------- one at a time


async def test_only_one_sprint_runs_at_a_time(factory: Factory):
    ctx = make_ctx(factory)
    running_sprint(ctx, "Login")
    later = ProductOwnerAgent(ctx).add_item("Relatório").story_id
    with pytest.raises(SprintError, match="só um sprint roda por vez"):
        MasterAgent(ctx).start_sprint([later])
    assert ctx.store.get_story(later)["stage"] == Stage.BACKLOG  # nothing moved
    board = SprintBoard(ctx.store, ctx.slug)
    planned = board.add(later)  # assembling the next one is fine
    with pytest.raises(SprintError, match="só um sprint roda por vez"):
        board.start(planned.id)
    await finish(ctx, "S-001")
    assert MasterAgent(ctx).start_sprint().id == planned.id
    ctx.close()


async def test_a_story_sent_back_to_the_backlog_leaves_the_running_sprint(factory: Factory):
    """Otherwise a card waiting in the backlog would hold its sprint open forever."""
    ctx = make_ctx(factory, dry_run=True)
    a, b = running_sprint(ctx, "Login", "Relatório")
    state = load_state(ctx, a)
    from loompa.engine.graph import block
    from loompa.engine.state import BlockedReason

    state = await block(ctx, state, BlockedReason.QUESTION, "dúvida", options=["a"])
    from loompa.engine.scheduler import save_state

    save_state(ctx, state, "block")
    await Scheduler(ctx).aanswer(state.blocked_message_id, FounderAnswer(option_key="skip"))
    sprint = SprintBoard(ctx.store, ctx.slug).get("S-001")
    assert sprint.story_ids == [b] and ctx.store.get_story(a)["stage"] == Stage.BACKLOG
    ctx.store.update_story(b, stage=Stage.DONE.value)
    await MasterAgent(ctx).close_finished_sprints()
    assert SprintBoard(ctx.store, ctx.slug).get("S-001").status == SprintStatus.CLOSED
    await ctx.aclose()


# ----------------------------------------------------------------- the meeting's choice


async def test_with_a_sprint_running_the_meeting_asks_what_it_is_about(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    running_sprint(ctx, "Login")
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.MEETING)
    assert conv.mode is None and conv.draft.items == []
    text = await chats.brief(conv.id)
    assert "O S-001 está rodando" in text and "pré-montar o próximo" in text
    for attempt in (
        lambda: chats.say(conv.id, "oi"),
        lambda: chats.propose(conv.id),
        lambda: chats.commit(conv.id),
    ):
        with pytest.raises(ConversationError, match="escolha primeiro"):
            await attempt()
    with pytest.raises(ConversationError, match="escolha primeiro"):
        chats.edit(conv.id, [])
    conv = chats.choose(conv.id, MeetingMode.CURRENT)
    assert conv.mode == MeetingMode.CURRENT and conv.draft.members == ["SF-001"]
    assert [(i.key, i.in_sprint, i.stage) for i in conv.draft.items] == [("SF-001", True, "SPEC")]
    assert "vamos olhar o S-001" in conv.turns[-1].text
    with pytest.raises(ConversationError, match="já sabe"):
        chats.choose(conv.id, MeetingMode.NEXT)
    await ctx.aclose()


async def test_adjusting_the_running_sprint(factory: Factory):
    seen: list[str] = []

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if (
            role_of(messages) == "product_owner"
            and "review of the running sprint" in messages[0].content
        ):
            seen.append(messages[-1].content)
            return json.dumps(
                {
                    "reply": "Tiro o relatório, recomeço o login e trago a exportação.",
                    "ops": [
                        {"op": "update", "ref": "SF-002", "in_sprint": False},
                        {"op": "restart", "ref": "SF-001", "reason": "usar a tabela nova"},
                        {"op": "update", "ref": "SF-004", "in_sprint": True},
                        {"op": "restart", "ref": "SF-004"},  # not in the sprint: refused
                    ],
                }
            )
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    a, b, c = running_sprint(ctx, "Login", "Relatório", "Perfil")
    waiting = ProductOwnerAgent(ctx).add_item("Exportar CSV").story_id  # SF-004
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.MEETING)
    chats.choose(conv.id, MeetingMode.CURRENT)
    turn = await chats.say(conv.id, "quero tirar o relatório e recomeçar o login")
    assert "não está no sprint em andamento" in " ".join(turn.ignored)
    assert (
        "## Running sprint S-001" in seen[0] and 'SF-002 · SPEC · intake · "Relatório"' in seen[0]
    )
    # the Product Owner's own turn brought SF-004 in: that turn is its review (SP-023 §5)
    assert chats.board.require(conv.id).draft.proposal.keys == [waiting]
    # a story that may be executing is only touched with the engine stopped
    assert chats.touches_work_in_flight(conv.id)
    lock = EngineLock(factory.paths.loompa / "engine.lock")
    lock.acquire()
    try:
        with pytest.raises(ConversationError, match="pause a esteira"):
            await chats.commit(conv.id)
    finally:
        lock.release()
    result = await chats.commit(conv.id)
    assert result.withdrawn == [b] and result.restarted == [a] and result.joined == [waiting]
    sprint = SprintBoard(ctx.store, ctx.slug).get("S-001")
    assert sprint.status == SprintStatus.RUNNING and sprint.story_ids == [a, c, waiting]
    assert ctx.store.get_story(b)["stage"] == Stage.BACKLOG
    assert ctx.store.get_story(waiting)["stage"] == Stage.SPEC  # admitted into the sprint
    restarted = load_state(ctx, a)
    assert restarted.phase == "intake" and "usar a tabela nova" in restarted.founder_notes
    conv = chats.board.require(conv.id, open_only=False)
    assert "S-001 ajustado" in conv.turns[-1].text and conv.result["joined"] == [waiting]
    await ctx.aclose()


async def test_cancelling_the_running_sprint(factory: Factory):
    ctx = make_ctx(
        factory,
        master_says(
            {"reply": "Cancelo.", "ops": [{"op": "cancel_sprint", "reason": "mudou tudo"}]}
        ),
    )
    a, b = running_sprint(ctx, "Login", "Relatório")
    ctx.store.update_story(a, stage=Stage.DONE.value)  # delivered before the cancel: it stays
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.MEETING)
    chats.choose(conv.id, MeetingMode.CURRENT)
    await chats.say(conv.id, "cancela o sprint")
    assert chats.board.require(conv.id).draft.cancel_sprint
    result = await chats.commit(conv.id)
    assert result.withdrawn == [b]
    sprint = SprintBoard(ctx.store, ctx.slug).get("S-001")
    assert sprint.status == SprintStatus.CANCELLED and sprint.story_ids == [a, b]  # the record
    assert ctx.store.get_story(b)["stage"] == Stage.BACKLOG
    assert ctx.store.get_story(a)["stage"] == Stage.DONE
    assert "S-001 foi cancelado" in chats.board.require(conv.id, open_only=False).turns[-1].text
    assert MasterAgent(ctx).start_sprint([b]).id == "S-002"  # nothing runs: a new one may start
    await ctx.aclose()


async def test_restart_and_cancel_belong_to_a_meeting_about_the_running_sprint(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.MEETING)
    assert conv.mode == MeetingMode.NEXT  # nothing running: it plans the next sprint
    report = chats.edit(conv.id, [{"op": "cancel_sprint"}, {"op": "restart", "ref": "SF-001"}])
    assert len(report.ignored) == 2 and not chats.board.require(conv.id).draft.cancel_sprint
    await ctx.aclose()


# --------------------------------------------------------------------- the next sprint


async def test_the_next_sprint_is_assembled_then_reviewed_and_started(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    running_sprint(ctx, "Login")
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.MEETING)
    conv = chats.choose(conv.id, MeetingMode.NEXT)
    assert "fica esperando o S-001 terminar" in conv.turns[-1].text
    po = ProductOwnerAgent(ctx)
    po.add_item("Relatório")
    po.add_item("Exportar CSV")
    await chats.say(conv.id, "SF-002 e SF-003")
    with pytest.raises(ConversationError, match="só um sprint roda por vez"):
        await chats.commit(conv.id, start_sprint=True)
    # the cards the Product Owner put in are its proposal, made in the same turn (C-122)
    assert chats.board.require(conv.id).draft.proposal is not None
    result = await chats.commit(conv.id, plan_next=True, goal="Relatórios")
    board = SprintBoard(ctx.store, ctx.slug)
    planned = board.get(result.sprint_id)
    assert planned.status == SprintStatus.OPEN and planned.story_ids == ["SF-002", "SF-003"]
    assert planned.goal == "Relatórios" and board.running().id == "S-001"
    assert {ctx.store.get_story(s)["stage"] for s in planned.story_ids} == {Stage.BACKLOG}
    closing = chats.board.require(conv.id, open_only=False).turns[-1].text
    assert "está montado" in closing and "abra uma reunião de sprint" in closing

    # the running sprint ends: nothing starts by itself, the founder is told how to go on
    await finish(ctx, "S-001")
    assert board.running() is None and board.get(planned.id).status == SprintStatus.OPEN
    note = [m for m in ctx.store.list_messages(ctx.slug) if "S-001 concluído" in m.title][0]
    assert f"O {planned.id} já está montado" in note.impact

    # the next meeting is there to review and start it
    conv = chats.open(ConversationKind.MEETING)
    text = await chats.brief(conv.id)
    assert f"O {planned.id} já está montado com 2 histórias" in text
    conv = chats.board.require(conv.id)
    assert conv.mode == MeetingMode.NEXT and conv.draft.sprint_id == planned.id
    assert [(i.key, i.in_sprint) for i in conv.draft.items] == [("SF-002", True), ("SF-003", True)]
    assert conv.draft.goal == "Relatórios"
    await chats.propose(conv.id)
    result = await chats.commit(conv.id, start_sprint=True)
    assert result.sprint_id == planned.id
    assert board.get(planned.id).status == SprintStatus.RUNNING
    await ctx.aclose()


async def test_the_one_turn_meeting_still_fills_the_backlog_while_a_sprint_runs(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    running_sprint(ctx, "Login")
    result = await MasterAgent(ctx).meeting("Relatório; CSV")
    assert [s["title"] for s in result["stories"]] == ["Relatório", "CSV"]
    await ctx.aclose()


# --------------------------------------------------------------------------------- API


def test_the_meeting_api_offers_the_choice_and_applies_it(client):
    ctx = client.app.state.hub.get("demo-hq").ctx
    a, b = running_sprint(ctx, "Login", "Relatório")
    body = client.post(f"{BASE}/conversations", json={"kind": "meeting"}).json()
    cid = body["conversation"]["id"]
    assert body["conversation"]["mode"] is None
    assert body["sprints"]["running"]["id"] == "S-001" and body["sprints"]["planned"] is None
    r = client.post(f"{BASE}/conversations/{cid}/messages", json={"text": "oi"})
    assert r.status_code == 409 and "escolha primeiro" in r.json()["detail"]
    body = client.post(f"{BASE}/conversations/{cid}/mode", json={"mode": "current"}).json()
    assert [i["stage"] for i in body["conversation"]["draft"]["items"]] == ["SPEC", "SPEC"]
    client.post(
        f"{BASE}/conversations/{cid}/draft",
        json={"ops": [{"op": "update", "ref": b, "in_sprint": False}]},
    )
    r = client.post(f"{BASE}/conversations/{cid}/commit", json={})
    assert r.status_code == 200 and r.json()["result"]["withdrawn"] == [b]
    assert r.json()["sprints"]["running"]["story_ids"] == [a]
    # the next sprint, assembled while this one runs, shows on the board
    other = client.post(f"{BASE}/conversations", json={"kind": "meeting"}).json()
    oid = other["conversation"]["id"]
    client.post(f"{BASE}/conversations/{oid}/mode", json={"mode": "next"})
    client.post(
        f"{BASE}/conversations/{oid}/draft",
        json={"ops": [{"op": "update", "ref": b, "in_sprint": True}]},
    )
    client.post(f"{BASE}/conversations/{oid}/propose")
    r = client.post(f"{BASE}/conversations/{oid}/commit", json={"plan_next": True})
    assert r.status_code == 200 and r.json()["result"]["sprint_id"] == "S-002"
    ov = client.get(f"{BASE}/overview").json()
    assert ov["sprint"]["id"] == "S-001" and ov["next_sprint"]["story_ids"] == [b]


def test_the_terminal_meeting_asks_too(git_repo, hub, monkeypatch):
    import loompa.cli.chat  # noqa: F401
    from loompa.cli.main import app
    from test_chat import init_factory, runner

    init_factory(git_repo, monkeypatch)
    for title in ("Login", "Relatório"):
        res = runner.invoke(app, ["story", "add", title, "--dry-run"])
        assert res.exit_code == 0, f"code={res.exit_code} out={res.output!r} exc={res.exception!r}"
    assert runner.invoke(app, ["sprint", "start", "--dry-run"]).exit_code == 0
    r = runner.invoke(
        app,
        ["chat", "meeting", "--dry-run"],
        input="tira o relatório\n/atual\n/excluir SF-002\n/sprint\n/aplicar\n",
    )
    assert r.exit_code == 0, r.stdout
    out = " ".join(r.stdout.replace("│", " ").split())  # Rich wraps the panels
    assert "O S-001 está rodando" in out and "/atual" in out
    assert "escolha primeiro" in out  # a message before the choice is not lost silently
    assert "vamos olhar o S-001" in out and "Comando desconhecido" in out  # no /sprint here
    assert "voltaram ao backlog: SF-002" in out
    r = runner.invoke(app, ["sprint", "status"])
    assert "SF-001" in r.stdout and "SF-002" not in r.stdout


def test_a_proposal_finished_after_the_founder_left_reaches_the_inbox(client):
    ctx = client.app.state.hub.get("demo-hq").ctx
    ProductOwnerAgent(ctx).add_item("Relatório")
    cid = client.post(f"{BASE}/conversations", json={"kind": "meeting"}).json()["conversation"][
        "id"
    ]
    notes = lambda: [  # noqa: E731
        m for m in ctx.store.list_messages(ctx.slug) if m.conversation_id == cid
    ]
    client.post(f"{BASE}/conversations/{cid}/propose")  # the meeting was open: no note
    assert notes() == []
    assert client.post(f"{BASE}/conversations/{cid}/detach").json() == {"ok": True}
    assert client.post(f"{BASE}/conversations/{cid}/propose").status_code == 200
    (note,) = notes()
    assert "sugestão do Product Owner" in note.title and note.sender == "Product Owner Loompa"
    assert not note.executive_audit()
    client.post(f"{BASE}/conversations/{cid}/propose")  # told once per departure
    assert len(notes()) == 1
    # closed and reopened while it worked: the open window shows it, no note
    client.post(f"{BASE}/conversations/{cid}/detach")
    body = client.get(f"{BASE}/conversations/{cid}").json()
    assert body["proposing"] is False
    client.post(f"{BASE}/conversations/{cid}/propose")
    assert len(notes()) == 1


def test_the_meeting_button_resumes_the_open_meeting(client):
    ctx = client.app.state.hub.get("demo-hq").ctx
    ProductOwnerAgent(ctx).add_item("Relatório")
    first = client.post(f"{BASE}/conversations", json={"kind": "meeting"}).json()["conversation"]
    listed = lambda: [c["id"] for c in client.get(f"{BASE}/overview").json()["conversations"]]  # noqa: E731
    assert first["id"] not in listed()  # nothing said, nothing proposed: not worth resuming
    client.post(f"{BASE}/conversations/{first['id']}/propose")
    assert first["id"] in listed()  # the Product Owner proposed in it
    again = client.post(f"{BASE}/conversations", json={"kind": "meeting"}).json()
    assert again["conversation"]["id"] == first["id"] and again["proposing"] is False
    assert len(again["conversation"]["turns"]) == len(first["turns"]) + 1  # no second briefing


async def test_a_paused_line_holds_the_proposal_and_the_play_resumes_it(factory: Factory):
    import asyncio

    ctx = make_ctx(factory, dry_run=True)
    ProductOwnerAgent(ctx).add_item("Relatório")
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.MEETING)
    ctx.router.holding = True  # the founder paused the line
    task = asyncio.create_task(chats.propose(conv.id))
    await asyncio.sleep(0.3)
    assert not task.done()
    ctx.router.holding = False  # play
    await asyncio.wait_for(task, 5)
    assert chats.board.require(conv.id).draft.proposal is not None
    await ctx.aclose()


async def test_the_meetings_ok_leaves_the_ranking_owed_and_done_once(factory: Factory):
    from loompa.agents.master import RERANK_PENDING

    ctx = make_ctx(factory, dry_run=True)
    po = ProductOwnerAgent(ctx)
    po.add_item("Relatório")
    po.add_item("Exportar CSV")
    po.add_item("Tema escuro")  # two cards left waiting: there is an order to rank
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.MEETING)
    chats.edit(conv.id, [{"op": "update", "ref": "SF-001", "in_sprint": True}])
    await chats.propose(conv.id)
    result = await chats.commit(conv.id, start_sprint=True, rank_later=True)
    assert result.sprint_id and ctx.store.get(RERANK_PENDING) == "1"
    ctx.router.holding = True  # paused while it ranks: waits, nothing lost
    master = MasterAgent(ctx)
    import asyncio

    task = asyncio.create_task(master.finish_rerank())
    await asyncio.sleep(0.3)
    assert not task.done()
    ctx.router.holding = False
    await asyncio.wait_for(task, 5)
    assert ctx.store.get(RERANK_PENDING) == ""
    await master.finish_rerank()  # nothing owed: a no-op
    await ctx.aclose()


async def test_discarding_a_meeting_cancels_the_proposal_running_in_it(client):
    import asyncio

    import httpx

    ctx = client.app.state.hub.get("demo-hq").ctx
    ProductOwnerAgent(ctx).add_item("Relatório")
    cid = client.post(f"{BASE}/conversations", json={"kind": "meeting"}).json()["conversation"][
        "id"
    ]
    ctx.router.holding = True  # the proposal waits on the pause
    transport = httpx.ASGITransport(app=client.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as ac:
        proposing = asyncio.create_task(ac.post(f"{BASE}/conversations/{cid}/propose"))
        await asyncio.sleep(0.3)
        r = await asyncio.wait_for(ac.post(f"{BASE}/conversations/{cid}/discard"), 5)
        assert r.status_code == 200 and r.json()["conversation"]["status"] == "discarded"
        assert (await asyncio.wait_for(proposing, 5)).status_code == 409
    ctx.router.holding = False
    again = client.post(f"{BASE}/conversations", json={"kind": "meeting"}).json()
    assert again["conversation"]["id"] != cid  # a fresh meeting


async def test_a_duplicate_in_the_running_sprint_is_retired_and_its_dependent_repointed(
    factory: Factory,
):
    """ADR-0063 §4 (tamagotchi SP-021, 17/10): SF-021 duplicated SF-023, already delivered, and
    SF-022 depended on SF-021. The meeting could only take both out of the sprint; now it retires
    the duplicate and points SF-022 at the delivery, with the panel's paused engine holding the
    lock."""
    from loompa.agents.master import engine_paused

    ctx = make_ctx(factory, dry_run_script)
    dup, dependent, delivered = running_sprint(ctx, "Cartão", "Apagar contagens", "Cartão bis")
    po = ProductOwnerAgent(ctx)
    po.set_dependencies(dependent, [dup, delivered])
    ctx.store.update_story(delivered, stage=Stage.DONE.value)
    ctx.store.update_story(dup, stage=Stage.DEV.value)
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.MEETING)
    chats.choose(conv.id, MeetingMode.CURRENT)
    refused = chats.edit(conv.id, [{"op": "retire", "ref": dup, "reason": "duplicata"}])
    assert f"/depende {dependent}" in " ".join(refused.ignored)
    chats.edit(conv.id, [{"op": "update", "ref": dependent, "depends_on": [delivered]}])
    chats.edit(conv.id, [{"op": "retire", "ref": dup, "reason": "duplicata"}])
    lock = EngineLock(factory.paths.loompa / "engine.lock")
    lock.acquire()
    try:
        assert not engine_paused(ctx.store, ctx.slug)
        with pytest.raises(ConversationError, match="pause a esteira"):
            await chats.commit(conv.id)
        ctx.emit("engine.pausing", reason="founder", running=[])
        ctx.emit("engine.paused", reason="founder")
        assert engine_paused(ctx.store, ctx.slug)
        result = await chats.commit(conv.id)
    finally:
        lock.release()
    assert result.retired == [dup] and result.withdrawn == []
    assert ctx.store.get_story(dup)["stage"] == Stage.CANCELLED
    assert ctx.store.get_story(dependent)["depends_on"] == [delivered]
    assert dependent in SprintBoard(ctx.store, ctx.slug).running().story_ids
    await ctx.aclose()


async def test_a_backlog_meeting_retires_a_card_once_its_dependent_is_repointed(factory: Factory):
    """Tamagotchi SP-022 (C-059, 18/10): /depende SF-022 took SF-021 off its base, but the
    retire check read only the backlog's bases outside a running-sprint meeting."""
    ctx = make_ctx(factory, dry_run_script)
    po = ProductOwnerAgent(ctx)
    dup = po.add_item("Cartão").story_id
    dependent = po.add_item("Apagar contagens").story_id
    po.set_dependencies(dependent, [dup])
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.MEETING)
    chats.edit(conv.id, [{"op": "update", "ref": dependent, "depends_on": []}])
    report = chats.edit(conv.id, [{"op": "retire", "ref": dup, "reason": "duplicata"}])
    assert not report.ignored
    await chats.commit(conv.id)
    assert ctx.store.get_story(dup)["stage"] == Stage.CANCELLED
    assert ctx.store.get_story(dependent)["depends_on"] == []
    await ctx.aclose()


async def test_the_founders_own_picks_survive_the_product_owners_proposal(factory: Factory):
    """ADR-0063 §10 (tamagotchi C-056): /incluir put 11 cards in; the proposal took 7 out."""
    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if role_of(messages) == "product_owner" and "Propose the sprint" in messages[0].content:
            return json.dumps(
                {"reply": "Sprint com 9 cards.", "picks": [{"ref": "SF-001", "in_sprint": False}]}
            )
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    po = ProductOwnerAgent(ctx)
    a = po.add_item("Login").story_id
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.MEETING)
    chats.edit(conv.id, [{"op": "update", "ref": a, "in_sprint": True}])
    await chats.propose(conv.id)
    conv = chats.board.require(conv.id)
    assert [i.story_id for i in conv.draft.in_sprint()] == [a]
    assert "Sprint com 1 cards" in conv.turns[-1].text
    await ctx.aclose()


def test_a_restart_reason_keeps_every_product_decision():
    """SP-032 (finding 182): 400 characters cut SF-038B's five decisions after the third."""
    from loompa.conversations import Draft, DraftItem, OpsReport, _restart

    draft = Draft(items=[DraftItem(key="SF-1", story_id="SF-1", title="t", in_sprint=True)], members=["SF-1"])
    reason = "; ".join(f"({i}) decisão de produto número {i} " + "x" * 120 for i in range(1, 6))
    _restart(draft, {"ref": "SF-1", "reason": reason}, OpsReport())
    assert draft.items[0].restart_reason.endswith("x" * 120) and "(5)" in draft.items[0].restart_reason


async def test_a_card_the_proposal_leaves_out_keeps_what_it_waits_for(factory: Factory):
    """app-batucada C-004 (22/11, finding 353): the proposal left SF-009 out with
    `depends_on: []`, and SF-009 lost its wait on SF-008, still in the backlog."""
    ctx = make_ctx(factory)
    po = ProductOwnerAgent(ctx)
    a = po.add_item("Treinar o corte").story_id
    b = po.add_item("Abrir pelo link").story_id
    po.set_dependencies(b, [a])

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if role_of(messages) == "product_owner" and "Propose the sprint" in messages[0].content:
            return json.dumps(
                {
                    "reply": "Só o corte.",
                    "picks": [
                        {"ref": a, "in_sprint": True, "depends_on": []},
                        {"ref": b, "in_sprint": False, "depends_on": []},
                    ],
                }
            )
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.MEETING)
    await chats.propose(conv.id)
    conv = chats.board.require(conv.id)
    left = conv.draft.find(b)
    assert left is None or left.depends_on == [a]
    await ctx.aclose()
