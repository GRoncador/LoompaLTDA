"""Product management: phases, epics, discovery and the PM (plan 16.2-16.8, ADR-0041)."""

from __future__ import annotations

import json
import time

import pytest
from fastapi.testclient import TestClient

from loompa.agents import Conversations, ProductOwnerAgent
from loompa.comms import FounderAnswer, audit_executive_text
from loompa.company import filled
from loompa.conversations import ConversationError, ConversationKind
from loompa.engine import Scheduler, Stage
from loompa.factory import Factory
from loompa.lifecycle import Lifecycle
from test_engine import factory, make_ctx  # noqa: F401


def test_a_personal_product_has_no_phases_and_a_commercial_one_five(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    lc = Lifecycle(ctx)
    assert lc.phases() == [] and lc.current() is None  # no phase layer at all (ADR-0069)
    assert lc.next_phase() is None and lc.progress() is None
    ctx.config.factory.kind = "commercial"
    keys = [p["key"] for p in lc.phases()]
    assert keys == ["mvp", "validation", "growth", "maturity", "sunset"]
    assert lc.current()["key"] == "mvp"


async def test_moving_phase_is_the_founders_decision_in_the_inbox(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    ctx.config.factory.kind = "commercial"
    lc = Lifecycle(ctx)
    lc.set_phase("mvp", goal="entender o problema", exit_criterion="5 entrevistas")
    msg = lc.propose_move("Simulação: as 5 entrevistas foram feitas.")
    assert msg is not None and "Passar para Validação" in msg.options[0].label
    assert lc.propose_move("de novo") is None  # asked once
    assert lc.current()["key"] == "mvp"  # nothing moves on its own
    await Scheduler(ctx).aanswer(msg.id, FounderAnswer(option_key="move"))
    assert lc.current()["key"] == "validation"
    assert {p["key"]: p["status"] for p in lc.phases()}["mvp"] == "done"


async def test_epics_are_born_from_the_pm_with_the_founders_ok_and_cards_link_to_them(
    factory: Factory,
):
    from loompa.agents.product_manager import ProductManagerAgent

    ctx = make_ctx(factory, dry_run=True)
    ctx.config.factory.kind = "commercial"  # the phase's progress (a personal one has none)
    lc = Lifecycle(ctx)
    proposals = await ProductManagerAgent(ctx).propose_epics()
    assert proposals[0]["name"] == "Primeiro uso"
    proposals.append({"name": "Relatórios", "goal": "ver o mês", "metric": "", "why": ""})
    msg = lc.ask_epics(proposals)
    assert [q.id for q in msg.questions] == ["e1", "e2"] and lc.epics() == []
    await Scheduler(ctx).aanswer(
        msg.id, FounderAnswer(option_key="answer", answers={"e1": "create", "e2": "skip"})
    )
    assert [e["name"] for e in lc.epics()] == ["Primeiro uso"]
    epic = lc.epics()[0]
    po = ProductOwnerAgent(ctx)
    sid = po.add_item("Tela de boas-vindas", epic="primeiro uso").story_id
    other = po.add_item("Exportar CSV", epic="Outro grupo").story_id
    assert ctx.store.get_story(sid)["epic_id"] == epic["id"]
    assert ctx.store.get_story(other)["epic_id"] == ""
    prog = lc.progress()
    assert (prog.done, prog.total, prog.percent) == (0, 1, 0)
    ctx.store.update_story(sid, stage="DONE")
    assert lc.progress().percent == 100
    assert "Primeiro uso" in lc.brief()


async def test_discovery_is_for_commercial_products_and_saved_only_with_the_ok(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.BRAINSTORM)
    await chats.say(conv.id, "Um app para dividir contas de casa")
    with pytest.raises(ConversationError, match="comerciais"):
        await chats.discover(conv.id)
    ctx.config.factory.kind = "commercial"
    await chats.discover(conv.id)  # in the background: the chat answers at once
    from loompa.discovery import wait

    msg = await wait(conv.id)
    assert chats.board.require(conv.id).turns[-1].text.startswith("A pesquisa de mercado ficou")
    assert "Lean Canvas" in msg.title and not msg.executive_audit()
    loompa = factory.paths.loompa
    assert not filled(loompa, "hypotheses")
    await Scheduler(ctx).aanswer(msg.id, FounderAnswer(option_key="save"))
    assert "Acreditamos que" in filled(loompa, "hypotheses")
    assert "Problema" in filled(loompa, "business")


def test_the_panel_shows_and_edits_the_product(factory: Factory, hub):
    from loompa.dashboard.app import create_app

    factory.config.factory.kind = "commercial"
    factory.save()
    with TestClient(create_app(dry_run=True, run_engine=False, store=hub)) as c:
        slug = factory.slug
        view = c.get(f"/api/factories/{slug}/product").json()
        assert view["discovery"] and view["phases"][0]["status"] == "current"
        r = c.put(
            f"/api/factories/{slug}/product/phases/mvp",
            json={"exit_criterion": "10 pessoas usando por 2 semanas"},
        )
        phase = r.json()["phases"][0]
        assert phase["exit_criterion"].startswith("10 pessoas") and "Simulação" in phase["measure"]
        r = c.post(f"/api/factories/{slug}/product/epics/propose")
        assert r.json()["proposed"] == 1
        assert c.post(f"/api/factories/{slug}/product/review").json()["exit_met"] == "unknown"
        overview = c.get(f"/api/factories/{slug}/overview").json()
        assert overview["phase"]["name"] == "MVP"


# ------------------------------------------------------------------ the portfolio (ADR-0067)
def _epics(lc: Lifecycle, *names: str) -> list[str]:
    return [lc.create_epic(n, goal=f"meta {n}", metric="m") for n in names]


def test_epics_queue_in_order_and_only_the_wip_limit_runs(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    lc = Lifecycle(ctx)
    a, b, c = _epics(lc, "A", "B", "C")
    status = lambda: {e["id"]: e["status"] for e in lc.epics()}  # noqa: E731
    assert status() == {a: "running", b: "running", c: "next"}  # epic_wip = 2
    lc.reorder([c, a, b])
    assert [e["id"] for e in lc.epics()] == [c, a, b]
    lc.set_epic_status(a, "dropped")  # a slot opens: the next in order is pulled
    assert status()[c] == "running"
    lc.set_epic_status(b, "later")
    assert [e["status"] for e in lc.epics(open_only=True)] == ["running", "later"]
    brief = lc.brief()
    assert brief.index("In progress") < brief.index("Later") and "do not plan" in brief


def test_an_epic_sent_back_to_next_gives_its_slot_to_the_next_one(factory: Factory):
    """app-batucada 20/11: E-001 sent to `next` came straight back to running."""
    ctx = make_ctx(factory, dry_run=True)
    lc = Lifecycle(ctx)
    a, b, c = _epics(lc, "A", "B", "C")
    status = lambda: {e["id"]: e["status"] for e in lc.epics()}  # noqa: E731
    lc.set_epic_status(a, "next")
    assert status() == {a: "next", b: "running", c: "running"}


def test_a_card_entering_a_sprint_starts_its_waiting_epic(factory: Factory):
    """app-batucada S-002 (22/11, finding 356): SF-011..013 of E-001, still `next`, entered the
    sprint and the epic stayed `next`, so the sprint's main work sat in an epic not in progress."""
    from loompa.agents.master import MasterAgent
    from loompa.conversations import Draft, DraftItem, render_draft

    ctx = make_ctx(factory, dry_run=True)
    lc = Lifecycle(ctx)
    a, b, c = _epics(lc, "A", "B", "C")
    po = ProductOwnerAgent(ctx)
    card = po.add_item("Cadastro").story_id
    po.set_card_epic(card, c, "epic", "do épico C")
    other = po.add_item("Fora").story_id
    item = DraftItem(key="k1", title="Cadastro", story_id=card, epic_id=c, in_sprint=True)
    text = render_draft(Draft(goal="g", items=[item]), lc.statuses())
    assert f"start when their cards enter the sprint: {c}" in text
    assert "start when" not in render_draft(Draft(goal="g", items=[item]))
    MasterAgent(ctx).start_sprint([card, other], goal="cadastro")
    status = {e["id"]: e["status"] for e in lc.epics()}
    assert status == {a: "running", b: "running", c: "running"}  # past the limit, by the OK
    assert lc.epics(status="running")[-1]["started_at"]
    assert lc.start_with_card(card) == ""  # already running: nothing again


async def test_a_delivered_epic_is_measured_before_the_founder_closes_it(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    lc = Lifecycle(ctx)
    (a,) = _epics(lc, "Primeiro uso")
    lc.update_epic(a, done_when="5 pessoas usaram", hypothesis="acreditamos que...")
    sid = ProductOwnerAgent(ctx).add_item("Tela de boas-vindas", epic="Primeiro uso").story_id
    assert lc.sweep() == []
    ctx.store.update_story(sid, stage="DONE")
    (msg,) = lc.sweep()
    assert lc.epics()[0]["status"] == "measuring" and not msg.executive_audit()
    assert "5 pessoas usaram" in msg.context and len(msg.title) <= 60
    assert lc.sweep() == []  # asked once
    await Scheduler(ctx).aanswer(msg.id, FounderAnswer(option_key="met"))
    assert lc.epics()[0]["status"] == "done"


async def test_an_epic_past_its_budget_share_asks_the_founder_once(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    lc = Lifecycle(ctx)
    (a,) = _epics(lc, "Relatórios")
    lc.update_epic(a, budget_usd=1.0)
    sid = ProductOwnerAgent(ctx).add_item("Exportar CSV", epic="Relatórios").story_id
    ctx.store.update_story(sid, cost_usd=0.85)
    (msg,) = lc.sweep()
    assert "teto" in msg.title and not msg.executive_audit()
    assert lc.sweep() == []
    await Scheduler(ctx).aanswer(msg.id, FounderAnswer(option_key="raise"))
    assert lc.epics()[0]["budget_usd"] == 1.5
    ctx.store.update_story(sid, cost_usd=1.6)
    lc.sweep()
    assert lc.over_budget(lc.epics()[0]) and "OVER BUDGET" in lc.brief()


async def test_the_pm_proposes_an_order_by_score_and_the_founder_applies_it(factory: Factory):
    from loompa.agents.product_manager import ProductManagerAgent

    ctx = make_ctx(factory, dry_run=True)
    lc = Lifecycle(ctx)
    a, b = _epics(lc, "A", "B")
    lc.update_epic(b, reach="200 pessoas por mês")  # the founder's reach decides the tie
    out = await ProductManagerAgent(ctx).review_portfolio()
    assert [s["id"] for s in out["scored"]] == [b, a]
    msg = ctx.store.get_message(out["message_id"])
    assert "RICE" in msg.context and not msg.executive_audit()
    assert lc.epics()[0]["id"] == a  # nothing moves on its own
    await Scheduler(ctx).aanswer(msg.id, FounderAnswer(option_key="apply"))
    assert [e["id"] for e in lc.epics()] == [b, a]


def test_objectives_frame_the_epics(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    lc = Lifecycle(ctx)
    oid = lc.save_objective("Ser usado toda semana", "10 pessoas ativas")
    (a,) = _epics(lc, "Lembretes")
    lc.update_epic(a, objective_id=oid)
    assert "Ser usado toda semana" in lc.brief() and "objective: Ser usado" in lc.brief()
    with pytest.raises(ValueError):
        lc.update_epic(a, objective_id="O-999")


def test_the_panel_orders_edits_and_configures_the_portfolio(factory: Factory, hub):
    from loompa.dashboard.app import create_app

    ctx = make_ctx(factory, dry_run=True)
    a, b, c = _epics(Lifecycle(ctx), "A", "B", "C")
    with TestClient(create_app(dry_run=True, run_engine=False, store=hub)) as cl:
        base = f"/api/factories/{factory.slug}/product"
        view = cl.put(f"{base}/epics", json={"ids": [c, b, a]}).json()
        assert [e["id"] for e in view["epics"]] == [c, b, a]
        view = cl.put(f"{base}/epics/{a}", json={"budget_usd": 3, "done_when": "x"}).json()
        ea = next(e for e in view["epics"] if e["id"] == a)
        assert ea["budget_usd"] == 3 and ea["done_when"] == "x" and ea["spent_usd"] == 0
        view = cl.put(f"{base}/settings", json={"epic_wip": 3}).json()
        assert view["settings"]["epic_wip"] == 3
        assert all(e["status"] == "running" for e in view["epics"])
        assert cl.put(f"{base}/settings", json={"epic_wip": 0}).status_code == 400
        overview = cl.get(f"/api/factories/{factory.slug}/overview").json()
        assert [e["id"] for e in overview["epics_running"]] == [c, b, a]  # the board's header
        view = cl.post(f"{base}/objectives", json={"title": "Uso semanal"}).json()
        assert view["objectives"][0]["id"] == "O-001"
        assert cl.post(f"{base}/portfolio").status_code == 200


async def test_the_scheduler_reviews_the_portfolio_every_n_closed_sprints(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    lc = Lifecycle(ctx)
    _epics(lc, "A", "B")
    sched = Scheduler(ctx)

    def close(n: int) -> None:
        ctx.store.put_sprint(
            {
                "id": f"SP-{n:03d}",
                "factory": ctx.slug,
                "status": "closed",
                "story_ids": [],
                "created_at": f"2026-10-0{n}",
                "started_at": f"2026-10-0{n}",
            }
        )

    pending = lambda: [  # noqa: E731
        m
        for m in ctx.store.list_messages(ctx.slug, "pending")
        if m.technical_ref == "lifecycle:portfolio"
    ]
    for n in (1, 2):
        close(n)
        await sched._review_portfolio()
    assert pending() == []
    close(3)
    lc.update_epic(lc.epics()[1]["id"], reach="50")
    await sched._review_portfolio()
    assert len(pending()) == 1


# ------------------------------------------------------- cards and epics (ADR-0068)
def test_a_cards_epic_is_checked_in_code_never_guessed(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    lc = Lifecycle(ctx)
    (a,) = _epics(lc, "Primeiro uso")
    po = ProductOwnerAgent(ctx)

    def filed(title: str, link: dict) -> dict:
        return ctx.store.get_story(po.add_item(title, link=link).story_id)

    ok = filed("Boas-vindas", {"fit": "epic", "epic_id": a.lower(), "epic_why": "reduz o abandono"})
    assert (ok["epic_id"], ok["epic_fit"], ok["epic_why"]) == (a, "epic", "reduz o abandono")
    no_why = filed("Tela X", {"fit": "epic", "epic_id": a})
    ghost = filed("Tela Y", {"fit": "epic", "epic_id": "E-999", "epic_why": "x"})
    assert (no_why["epic_id"], no_why["epic_fit"]) == ("", "")  # no sentence, no link
    assert (ghost["epic_id"], ghost["epic_fit"]) == ("", "")
    assert filed("Corrigir botão", {"fit": "outside"})["epic_fit"] == "outside"
    assert ProductOwnerAgent(ctx).add_item("Achado", origin="kaizen").story_id
    assert {s["title"] for s in lc.orphans()} == {"Tela X", "Tela Y"}
    assert "E-001 Primeiro uso" in lc.brief() and "`epic_id`" in lc.brief()


async def test_a_card_that_opens_a_new_bet_asks_the_founder(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    lc = Lifecycle(ctx)
    _epics(lc, "Primeiro uso")
    sid = (
        ProductOwnerAgent(ctx)
        .add_item("Compartilhar por link", link={"fit": "new", "new_epic": "Viralidade"})
        .story_id
    )
    assert ctx.store.get_story(sid)["epic_fit"] == "new"
    (msg,) = [m for m in ctx.store.list_messages(ctx.slug, "pending") if m.story_id == sid]
    assert "épico novo" in msg.title and not msg.executive_audit()
    await Scheduler(ctx).aanswer(msg.id, FounderAnswer(option_key="create"))
    epic = lc.epic_by_name("Viralidade")
    assert epic is not None and ctx.store.get_story(sid)["epic_id"] == epic["id"]


async def test_a_brainstorm_opened_from_an_epic_files_its_cards_in_it(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    (a,) = _epics(Lifecycle(ctx), "Primeiro uso")
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.BRAINSTORM)
    with pytest.raises(ConversationError):
        chats.focus_epic(conv.id, "E-999")
    chats.focus_epic(conv.id, a)
    await chats.say(conv.id, "Como melhorar o onboarding?")
    await chats.approve(conv.id)
    split = chats.board.require(conv.id).draft.split
    assert all((c.epic_id, c.epic_fit) == (a, "epic") for c in split)
    result = await chats.commit(conv.id)
    assert ctx.store.get_story(result.created[0])["epic_id"] == a


async def test_a_direction_that_looks_like_an_epic_becomes_one_before_the_first_ok(
    factory: Factory, hub
):
    """ADR-0071: the founder turns a brainstorm's direction into a new epic (named, with a
    metric) before approving it, and the split's cards are born in that epic."""
    from loompa.dashboard.app import create_app

    ctx = make_ctx(factory, dry_run=True)
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.BRAINSTORM)
    await chats.say(conv.id, "Lembretes; histórico; exportar")
    with pytest.raises(ConversationError):  # an epic needs a name and a metric
        chats.choose_epic(conv.id, "new", name="Lembretes")
    with TestClient(create_app(dry_run=True, run_engine=False, store=hub)) as cl:
        url = f"/api/factories/{factory.slug}/conversations/{conv.id}/epic-choice"
        body = {"choice": "new", "name": "Lembretes", "goal": "não esquecer", "metric": "% em dia"}
        r = cl.post(url, json=body).json()
        assert r["conversation"]["draft"]["epic_choice"] == "new"
    (epic,) = Lifecycle(ctx).epics()
    assert (epic["name"], epic["metric"]) == ("Lembretes", "% em dia")
    assert chats.board.require(conv.id).draft.focus_epic == epic["id"]
    await chats.approve(conv.id)
    split = chats.board.require(conv.id).draft.split
    assert split and all((c.epic_id, c.epic_fit) == (epic["id"], "epic") for c in split)
    with pytest.raises(ConversationError):  # after the first OK the choice is closed
        chats.choose_epic(conv.id, "none")


def test_no_new_epic_keeps_a_new_bet_card_outside_and_a_focus_reaches_the_models():
    from types import SimpleNamespace

    from loompa.agents.product_owner import _split
    from loompa.conversations import Draft, DraftItem, render_brainstorm

    ideas = [DraftItem(key="D1", title="Compartilhar")]
    data = {"cards": [{"title": "Compartilhar", "ideas": ["D1"], "fit": "new", "new_epic": "Viral"}]}
    split, _ = _split(data, SimpleNamespace(items=ideas, epic_choice="none"), {})
    assert (split[0].epic_fit, split[0].new_epic) == ("outside", "")  # never asked again
    split, _ = _split(data, SimpleNamespace(items=ideas), {})
    assert split[0].epic_fit == "new"  # no answer: the per-card question stands
    text = render_brainstorm(Draft(direction="x", focus_epic="E-002"))
    assert "Focused epic: E-002" in text and "only what this brainstorm adds" in text


async def test_a_brainstorm_creates_the_epics_of_its_rumo_and_gathers_their_cards(
    factory: Factory, hub
):
    """ADR-0072 (tamagotchi C-095): asked to organise the backlog in epics, a brainstorm used to
    file one card "write the document of epics". Epics are now `epic` ops, created at the first
    OK with their cards linked; with no idea left, nothing goes to the Product Owner."""
    from loompa.conversations import apply_ops, render_brainstorm

    ctx = make_ctx(factory, dry_run=True)
    po = ProductOwnerAgent(ctx)
    x, y = (po.add_item(t).story_id for t in ("Corrigir o salvamento", "Domínio próprio"))
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.BRAINSTORM)
    conv.draft.direction = "Organizar o backlog em épicos"
    ops = [
        {"op": "epic", "name": "Estabilidade", "goal": "sem perder dados", "metric": "", "cards": [x]},
        {"op": "epic", "name": "Publicar", "goal": "no ar", "metric": "visitas/semana",
         "cards": [y, "S-404"]},
    ]  # fmt: skip
    report = apply_ops(conv.draft, ops, chats.board.cards(), brainstorm=True)
    assert any("S-404" in i for i in report.ignored)  # only open backlog cards are gathered
    assert [e.cards for e in conv.draft.epics] == [[x], [y]]
    assert "EP2 · Publicar" in render_brainstorm(conv.draft)
    chats.board.save(conv)
    with pytest.raises(ConversationError):  # an epic without a metric is not a bet yet
        await chats.approve(conv.id)
    conv = chats.board.require(conv.id)
    apply_ops(conv.draft, [{"op": "epic", "ref": "EP1", "metric": "erros/semana"}], {}, brainstorm=True)
    chats.board.save(conv)
    turn = await chats.approve(conv.id)
    lc = Lifecycle(ctx)
    a, b = (lc.epic_by_name(n)["id"] for n in ("Estabilidade", "Publicar"))
    assert ctx.store.get_story(x)["epic_id"] == a and ctx.store.get_story(y)["epic_id"] == b
    conv = chats.board.require(conv.id, open_only=False)
    assert conv.status.value == "committed" and conv.draft.split == []  # no idea: no card
    assert a in turn.reply and not audit_executive_text(turn.reply)
    assert len(lc.epics()) == 2  # created once
    report = apply_ops(conv.draft, [{"op": "epic", "ref": "EP1", "drop": True}], {}, brainstorm=True)
    assert report.ignored and len(conv.draft.epics) == 2  # created: it is the portfolio's now


async def test_epics_of_the_rumo_are_created_only_when_the_founder_saves(factory: Factory):
    """ADR-0079 (tamagotchi C-106): created at the first OK, E-007 outlived the PM's "edito o
    E-004" and the PO's "o E-007 é cancelado". Now the first OK writes nothing; a split card that
    serves the new epic names it by its key and points at it once it exists."""
    from loompa.conversations import apply_ops, commit_preview

    ctx = make_ctx(factory, dry_run=True)
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.BRAINSTORM)
    await chats.say(conv.id, "Lembretes de vencimento")
    conv = chats.board.require(conv.id)
    apply_ops(conv.draft, [{"op": "epic", "name": "Lembretes", "metric": "% em dia"}], {}, brainstorm=True)
    conv.draft.questions = []
    chats.board.save(conv)
    await chats.approve(conv.id)
    conv = chats.board.require(conv.id)
    assert Lifecycle(ctx).epics() == [] and conv.draft.split  # nothing written yet
    assert "cria o épico “Lembretes”" in commit_preview(conv.draft)
    conv.draft.split[0].epic_id, conv.draft.split[0].epic_why = "EP1", "lembra no prazo"
    conv.draft.questions = []
    chats.board.save(conv)
    await chats.commit(conv.id)
    (epic,) = Lifecycle(ctx).epics()
    conv = chats.board.require(conv.id, open_only=False)
    sid = conv.result["created"][0]
    assert ctx.store.get_story(sid)["epic_id"] == epic["id"]
    assert epic["id"] in conv.turns[-1].text


async def test_a_rumo_saved_at_its_single_ok_waits_for_the_cards_to_retire(factory: Factory):
    """SP-035 (C-107): the rumo changed E-004 and proposed four store cards to retire; its single
    OK saved it with the four still waiting, and they stayed in the backlog as in C-106."""
    from loompa.conversations import apply_ops

    ctx = make_ctx(factory, dry_run=True)
    eid = Lifecycle(ctx).create_epic("Publicação", metric="no ar")
    sid = ProductOwnerAgent(ctx).add_item("Empacotar para a loja").story_id
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.BRAINSTORM)
    cards = chats.board.cards()
    ops = [
        {"op": "direction", "text": "sem loja"},
        {"op": "epic", "epic_id": eid, "goal": "site gratuito e PWA"},
        {"op": "retire", "ref": sid, "reason": "sem loja"},
    ]
    apply_ops(conv.draft, ops, cards, brainstorm=True, by_model=True, epics={eid: "Publicação"})
    assert conv.draft.epic_edits and conv.draft.grooming
    chats.board.save(conv)
    with pytest.raises(ConversationError, match=f"aceitar ou manter\\): {sid}"):
        await chats.approve(conv.id)
    chats.edit(conv.id, [{"op": "groom", "ref": sid, "accept": True}])
    await chats.approve(conv.id)
    assert chats.board.require(conv.id, open_only=False).status.value == "committed"
    assert ctx.store.get_story(sid)["stage"] == Stage.CANCELLED


def test_ending_an_epic_leaves_its_waiting_cards_for_the_grooming(factory: Factory):
    """SP-035 (C-107): E-007 ended and SF-050 stayed in it; the meeting counted no orphan and
    the Product Owner's grooming never offered to place it."""
    ctx = make_ctx(factory, dry_run=True)
    lc = Lifecycle(ctx)
    eid = lc.create_epic("Publicação duplicada", metric="no ar")
    po = ProductOwnerAgent(ctx)
    sid = po.add_item("Pasta dist").story_id
    po.set_card_epic(sid, eid)
    other = po.add_item("Outro").story_id
    po.set_card_epic(other, eid)
    ctx.store.update_story(other, epic_fit="epic")  # a card left in an ended epic by older code
    lc.set_epic_status(eid, "dropped")
    row = ctx.store.get_story(sid)
    assert (row["epic_id"], row["epic_fit"]) == ("", "")
    assert sid in {s["id"] for s in lc.orphans()}
    ctx.store.update_story(other, epic_id=eid)
    assert other in {s["id"] for s in lc.orphans()}


def test_the_founder_creates_an_epic_from_entregas(factory: Factory, hub):
    from loompa.dashboard.app import create_app

    with TestClient(create_app(dry_run=True, run_engine=False, store=hub)) as cl:
        url = f"/api/factories/{factory.slug}/product/epics"
        assert cl.post(url, json={"name": "Publicar"}).status_code == 400  # a metric is required
        view = cl.post(url, json={"name": "Publicar", "metric": "visitas/semana"}).json()
        (e,) = view["epics"]
        assert (view["created"], e["name"], e["metric"]) == (e["id"], "Publicar", "visitas/semana")
        # a brainstorm whose rumo is only epics ends at the first OK, through the panel too
        ctx = make_ctx(factory, dry_run=True)
        sid = ProductOwnerAgent(ctx).add_item("Domínio próprio").story_id
        conv = Conversations(ctx).open(ConversationKind.BRAINSTORM)
        base = f"/api/factories/{factory.slug}/conversations/{conv.id}"
        op = {"op": "epic", "name": "No ar", "metric": "visitas", "cards": [sid]}
        cl.post(f"{base}/draft", json={"ops": [op, {"op": "direction", "text": "épicos"}]})
        r = cl.post(f"{base}/approve")
        assert r.status_code == 200 and r.json()["conversation"]["status"] == "committed"
        assert ctx.store.get_story(sid)["epic_id"] != ""


def test_grooming_links_an_undecided_card_on_save(factory: Factory):
    from loompa.agents.master import MasterAgent
    from loompa.agents.product_owner import groom_proposals
    from loompa.conversations import ConversationBoard, Draft, OpsReport, materialize

    ctx = make_ctx(factory, dry_run=True)
    (a,) = _epics(Lifecycle(ctx), "Primeiro uso")
    po = ProductOwnerAgent(ctx)
    x, y, z = (po.add_item(t).story_id for t in ("Alfa", "Beta", "Gama"))
    po.set_card_epic(z, "", "outside")
    cards = ConversationBoard(ctx.store, ctx.slug).cards()
    data = {
        "cards": [
            {"ref": x, "verdict": "link", "epic_id": a, "reason": "ajuda a métrica"},
            {"ref": y, "verdict": "link", "epic_id": "E-777", "reason": "?"},  # not open
            {"ref": z, "verdict": "link", "epic_id": a, "reason": "já decidido"},
        ]
    }
    props = groom_proposals(data, [x, y, z], cards, [a])
    assert [(g.ref, g.epic_id) for g in props] == [(x, a)]
    draft = Draft()
    assert materialize(draft, props[0], cards, OpsReport())
    MasterAgent(ctx)._relink_cards(draft)
    assert ctx.store.get_story(x)["epic_id"] == a


def test_the_meeting_and_the_report_show_where_the_effort_goes(factory: Factory):
    from loompa.meeting_status import product_status
    from loompa.sprint_report import mix_line, work_mix

    ctx = make_ctx(factory, dry_run=True)
    lc = Lifecycle(ctx)
    _epics(lc, "Primeiro uso")
    ProductOwnerAgent(ctx).add_item("Sem decisão")
    text = product_status(ctx)
    assert "1 card no backlog sem épico decidido" in text and "pelo menos 70%" in text
    assert "70%" in lc.allocation()
    mix = work_mix(
        [
            {"epic_id": "E-001", "cost_usd": 3.0},
            {"epic_fit": "outside", "cost_usd": 1.0},
            {"cost_usd": 0.0},
            {"epic_id": "E-001", "cost_usd": 0.0},
        ]
    )
    assert mix_line(mix) == (
        "**Onde foi o esforço:** 2 de épicos (50%, 75% do custo), 1 fora de épico (25%, 25% do "
        "custo), 1 sem decisão (25%, 0% do custo)."
    )


def test_the_founder_moves_a_card_between_epics_on_the_panel(factory: Factory, hub):
    from loompa.dashboard.app import create_app

    ctx = make_ctx(factory, dry_run=True)
    (a,) = _epics(Lifecycle(ctx), "Primeiro uso")
    sid = ProductOwnerAgent(ctx).add_item("Alfa").story_id
    with TestClient(create_app(dry_run=True, run_engine=False, store=hub)) as cl:
        url = f"/api/factories/{factory.slug}/stories/{sid}/epic"
        assert cl.put(url, json={"epic_id": a}).json()["epic_id"] == a
        assert cl.put(url, json={"fit": "outside"}).json() == {
            "epic_id": "",
            "epic_fit": "outside",
            "epic_why": "",
        }
        assert cl.put(url, json={"epic_id": "E-404"}).status_code == 400


# ------------------------------------------------------------- phases (ADR-0069)
def _commercial(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    ctx.config.factory.kind = "commercial"
    return ctx, Lifecycle(ctx)


def test_a_personal_product_has_epics_and_no_phase_layer(factory: Factory):
    from loompa.meeting_status import product_status

    ctx = make_ctx(factory, dry_run=True)
    lc = Lifecycle(ctx)
    _epics(lc, "Lembretes")
    brief = lc.brief()
    assert "Product phase" not in brief and "E-001 Lembretes" in brief
    status = product_status(ctx)
    assert "Fase" not in status and "Lembretes" in status
    assert lc.epics()[0]["phase"] == ""


async def test_a_phase_move_carries_the_open_epics_and_asks_which_stay(factory: Factory):
    ctx, lc = _commercial(factory)
    a, b = _epics(lc, "A", "B")
    msg = lc.move_to("validation")
    assert {e["phase"] for e in lc.epics()} == {"validation"} and len(msg.questions) == 2
    assert "E-001 A" in lc.brief()  # never invisible to the proposal
    await Scheduler(ctx).aanswer(
        msg.id, FounderAnswer(option_key="answer", answers={"c1": "keep", "c2": "drop"})
    )
    assert {e["id"]: e["status"] for e in lc.epics()} == {a: "running", b: "dropped"}


async def test_the_gate_can_go_hold_pivot_or_end(factory: Factory):
    from loompa.agents.product_manager import ProductManagerAgent

    ctx, lc = _commercial(factory)
    lc.move_to("validation")
    msg = lc.propose_move("Simulação.")
    assert [o.key for o in msg.options] == ["move", "stay", "pivot", "end"]
    await Scheduler(ctx).aanswer(
        msg.id, FounderAnswer(option_key="pivot", text="Acreditamos que o problema é outro")
    )
    assert lc.current()["key"] == "mvp"
    phases = {p["key"]: p for p in lc.phases()}
    assert phases["validation"]["status"] == "planned"
    assert "outro" in json.loads(phases["validation"]["history"])[0]["note"]
    lc.end_product("sem mercado")
    assert lc.current()["key"] == "sunset" and lc.next_phase() is None
    assert "no epic work" in lc.allocation() and lc.epic_share() == 0
    assert await ProductManagerAgent(ctx).propose_epics() == []


def test_each_phase_sets_its_rigor(factory: Factory):
    ctx, lc = _commercial(factory)
    assert lc.design_gate() == "light" and not lc.mutation_on()
    assert "smallest thing" in lc.brief()
    lc.move_to("growth")
    assert lc.design_gate() == "full" and lc.mutation_on()
    lc.move_to("maturity")
    assert lc.epic_share() == 0.5
    ctx.config.design.gate = "off"  # the founder's own setting wins over the phase
    assert lc.design_gate() == "off"


def test_only_early_phases_have_a_box_and_epics_are_carved_from_it(factory: Factory):
    ctx, lc = _commercial(factory)
    a, b = _epics(lc, "A", "B")
    lc.set_phase("mvp", budget_usd=10, deadline="2099-12-31")
    with pytest.raises(ValueError, match="não tem prazo nem orçamento"):
        lc.set_phase("growth", budget_usd=50)
    lc.update_epic(a, budget_usd=6, deadline="2099-06-30")
    with pytest.raises(ValueError, match="sobram US\\$ 4.00"):
        lc.update_epic(b, budget_usd=5)
    with pytest.raises(ValueError, match="prazo da fase"):
        lc.update_epic(b, deadline="2100-01-10")
    with pytest.raises(ValueError, match="US\\$ 6.00"):
        lc.set_phase("mvp", budget_usd=5)
    assert lc.allocated("mvp") == 6


async def test_a_passed_deadline_asks_the_founder_once(factory: Factory):
    ctx, lc = _commercial(factory)
    lc.set_phase("mvp", deadline="2020-01-01")
    (msg,) = lc.sweep()
    assert "prazo" in msg.title and not msg.executive_audit() and lc.sweep() == []
    await Scheduler(ctx).aanswer(msg.id, FounderAnswer(option_key="extend"))
    assert lc.current()["deadline"] == "2020-01-15"


async def test_the_exit_is_measured_and_the_founder_is_asked_for_the_number(factory: Factory):
    from loompa.agents.product_manager import ProductManagerAgent

    ctx, lc = _commercial(factory)
    lc.set_phase("mvp", metric="entrevistas que confirmam", target=8, unit="pessoas")
    for n in (1, 2):
        ctx.store.put_sprint(
            {
                "id": f"SP-{n:03d}",
                "factory": ctx.slug,
                "status": "closed",
                "story_ids": [],
                "created_at": f"2099-01-0{n}",
                "started_at": f"2099-01-0{n}",
            }
        )
    msg = lc.ask_facts()
    assert msg is not None and not msg.executive_audit() and lc.ask_facts() is None
    await Scheduler(ctx).aanswer(msg.id, FounderAnswer(option_key="answer", text="5 pessoas"))
    assert [r["value"] for r in lc.readings()] == [5.0]
    assert "5 de 8 pessoas" in lc.metric_line(lc.current())
    assert "main key result" in lc.brief()
    lc.add_reading(9)
    review = await ProductManagerAgent(ctx).review_phase()
    assert review["exit_met"] == "yes" and "meta" in review["evidence"]


def test_the_panel_edits_the_phase_box_metric_and_gate(factory: Factory, hub):
    from loompa.dashboard.app import create_app

    factory.config.factory.kind = "commercial"
    factory.save()
    with TestClient(create_app(dry_run=True, run_engine=False, store=hub)) as c:
        base = f"/api/factories/{factory.slug}/product"
        r = c.put(f"{base}/phases/mvp", json={"budget_usd": 20, "metric": "x", "target": 3})
        ph = r.json()["phases"][0]
        assert ph["budget_usd"] == 20 and ph["bounded"] and ph["metric_hint"]
        assert c.put(f"{base}/phases/growth", json={"deadline": "2099-01-01"}).status_code == 400
        view = c.post(f"{base}/readings", json={"value": 3}).json()
        assert view["phases"][0]["reached"]
        assert c.post(f"{base}/pivot", json={"note": ""}).status_code == 400
        view = c.post(f"{base}/end", json={"note": "fim"}).json()
        assert next(p for p in view["phases"] if p["status"] == "current")["key"] == "sunset"


def test_the_phase_spends_only_what_its_epics_cost_while_it_was_current(factory: Factory):
    ctx, lc = _commercial(factory)
    (a,) = _epics(lc, "A")
    po = ProductOwnerAgent(ctx)
    sid = po.add_item("Do A", link={"fit": "epic", "epic_id": a, "epic_why": "move a métrica"})
    loose = po.add_item("Avulso", link={"fit": "outside"}).story_id

    def call(story: str, usd: float) -> None:
        ctx.store.record_usage(
            factory=ctx.slug,
            story_id=story,
            agent="Worker Loompa",
            role="worker",
            provider="p",
            model="m",
            tier="tier2",
            cost_usd=usd,
        )
        time.sleep(0.005)  # a gate in the same millisecond would take the call into the next phase

    call(sid.story_id, 1.25)
    call(loose, 9.0)  # outside any epic: not the phase's
    assert lc.phase_spent() == 1.25
    lc.move_to("validation")  # the epic comes along; its past cost stays in the MVP
    call(sid.story_id, 0.5)
    assert (lc.phase_spent("mvp"), lc.phase_spent("validation")) == (1.25, 0.5)
    lc.pivot("Acreditamos que é outro problema")  # Discovery is current again
    call(sid.story_id, 0.25)
    assert (lc.phase_spent("mvp"), lc.phase_spent("validation")) == (1.5, 0.5)


def test_the_entregas_tab_shows_an_epic_and_a_phase_over_the_sprints(factory: Factory, hub):
    from loompa.dashboard.app import create_app

    factory.config.factory.kind = "commercial"
    factory.save()
    ctx = make_ctx(factory, dry_run=True)
    ctx.config.factory.kind = "commercial"
    lc = Lifecycle(ctx)
    lc.phases()  # the MVP becomes current now, before the epic and its cards
    (a,) = _epics(lc, "Primeiro uso")
    link = {"fit": "epic", "epic_id": a, "epic_why": "reduz o abandono"}
    po = ProductOwnerAgent(ctx)
    x, y, z = (po.add_item(t, link=link).story_id for t in ("Alfa", "Beta", "Gama"))
    ctx.store.update_story(x, stage="DONE", cost_usd=2.0)
    ctx.store.update_story(y, stage="DONE", cost_usd=1.0)
    for n, ids in ((1, [x]), (2, [y, z, "S-999"])):
        ctx.store.put_sprint(
            {
                "id": f"SP-00{n}",
                "factory": ctx.slug,
                "status": "closed",
                "story_ids": ids,
                "created_at": "2026-01-01",
                "started_at": f"2099-01-0{n}",
                "closed_at": f"2099-01-0{n}T12:00:00",
            }
        )
    with TestClient(create_app(dry_run=True, run_engine=False, store=hub)) as cl:
        base = f"/api/factories/{factory.slug}/product"
        d = cl.get(f"{base}/epics/{a}").json()
        assert [s["id"] for s in d["stories"]] == [x, y, z]
        assert (
            d["stories"][0]["sprint"] == "SP-001" and d["stories"][0]["why"] == "reduz o abandono"
        )
        sp1, sp2 = d["sprints"]
        # done from the end of the sprint that delivered it, not from the card's last change
        assert (sp1["scope"], sp1["done"], sp1["delivered"], sp1["cost_usd"]) == (3, 1, 1, 2.0)
        assert (sp2["done"], sp2["delivered"], sp2["share"]) == (2, 1, 0.67)
        # each closed sprint delivered one card: one left, one sprint, at US$ 1.50 per card
        assert d["forecast"] == {
            "left": 1,
            "pace": 1.0,
            "sprints_left": 1,
            "per_card_usd": 1.5,
            "left_usd": 1.5,
        }
        assert d["score"] is None  # the PM never scored it
        p = cl.get(f"{base}/phases/mvp").json()
        assert [e["id"] for e in p["epics"]] == [a] and p["box"]["days_in"] == 0
        assert p["forecast"]["left"] == 1 and len(p["sprints"]) == 2
        assert cl.get(f"{base}/epics/E-404").status_code == 404
        assert cl.get(f"{base}/phases/nope").status_code == 404


def test_an_epic_name_is_cut_between_words():
    """tamagotchi E-004 (SP-035, finding 202) was saved as "…pelo navegador (", cut at 80."""
    from loompa.comms.executive import short_name

    long = "Publicação sem loja: site gratuito e PWA no Android e iPhone pelo navegador (sem custo)"
    out = short_name(long)
    assert len(out) <= 80 and out.endswith("navegador") and long.startswith(out)
    assert short_name("  E-1  curto ") == "E-1 curto"


def test_a_product_in_the_old_discovery_phase_goes_on_in_the_mvp(factory: Factory):
    """ADR-0090: discovery and MVP are one phase; what a factory set for discovery carries over."""
    ctx, lc = _commercial(factory)
    store, slug = ctx.store, ctx.slug
    for row in store.list_phases(slug):  # as the factory was before: discovery current
        store._x("DELETE FROM phases WHERE factory = ? AND key = ?", (slug, row["key"]))
    store.upsert_phase(slug, "discovery", name="Descoberta", position=0, status="current",
                       goal="testar com alunos", exit_criterion="5 alunos por 2 semanas",
                       budget_usd=10.0, started_at="2026-11-01T00:00:00+00:00")  # fmt: skip
    store.upsert_phase(slug, "mvp", name="MVP", position=1, status="planned")
    eid = store.upsert_epic({"factory": slug, "name": "Treino", "phase": "discovery"})
    cur = lc.current()
    assert cur["key"] == "mvp" and cur["name"] == "MVP" and cur["position"] == 0
    assert cur["exit_criterion"] == "5 alunos por 2 semanas" and cur["budget_usd"] == 10.0
    assert cur["started_at"].startswith("2026-11-01")
    assert next(e for e in lc.epics() if e["id"] == eid)["phase"] == "mvp"
    assert "discovery" not in [p["key"] for p in store.list_phases(slug)]
