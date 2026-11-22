"""ADR-0038: the Product Owner grooms the backlog at every Sprint Meeting that plans a sprint.

tamagotchi, 10/10: the founder had to ask by name to retire S-098, a finding that asked for the
opposite of a newer card. Every waiting card is judged (keep, retire, merge, split); the factory's
own cards are checked by the Master and land in the draft, the founder's wait for a yes, and
nothing leaves the backlog until the meeting is saved."""

from __future__ import annotations

import json
from typing import Any

from loompa.agents import Conversations, ProductOwnerAgent
from loompa.agents.dryrun import dry_run_script, role_of
from loompa.agents.product_owner import groom_proposals
from loompa.conversations import ConversationBoard, ConversationKind, Draft, apply_ops
from loompa.factory import Factory
from loompa.llm import Message
from test_engine import factory, make_ctx  # noqa: F401


def _cards(ctx):
    return ConversationBoard(ctx.store, ctx.slug).cards()


def test_the_verdicts_are_checked_in_code(factory: Factory):  # noqa: F811
    ctx = make_ctx(factory)
    po = ProductOwnerAgent(ctx)
    a, b, c, d = (po.add_item(t).story_id for t in ("Alfa", "Beta", "Gama", "Delta"))
    cards = _cards(ctx)
    data = {
        "cards": [
            {"ref": a, "verdict": "keep", "reason": "x"},
            {"ref": b, "verdict": "merge", "into": c, "reason": "mesma coisa"},
            {"ref": c, "verdict": "merge", "into": d, "reason": "também"},  # C is leaving: B's goes
            {"ref": d, "verdict": "split", "parts": [{"title": "só uma"}], "reason": "x"},
            {"ref": "S-999", "verdict": "retire", "reason": "não foi dado"},
            {"ref": a, "verdict": "retire", "reason": "repetido"},
        ]
    }
    props = groom_proposals(data, [a, b, c, d], cards)
    # the first verdict on a card stands (A is kept), and B's merge goes with C leaving
    assert [(g.ref, g.action, g.into) for g in props] == [(c, "merge", d)]


def test_a_proposal_lands_in_the_draft_and_leaves_it_again(factory: Factory):  # noqa: F811
    from loompa.conversations import GroomProposal

    ctx = make_ctx(factory)
    po = ProductOwnerAgent(ctx)
    a, b, c = (po.add_item(t).story_id for t in ("Alfa", "Beta", "Gama"))
    draft = Draft(
        grooming=[
            GroomProposal(ref=a, action="merge", into=b, reason="pede o mesmo", founder=True),
            GroomProposal(
                ref=c,
                action="split",
                parts=[{"title": "Parte um"}, {"title": "Parte dois"}],
                founder=True,
            ),
        ]
    )
    cards = _cards(ctx)
    report = apply_ops(draft, [{"op": "groom", "ref": a, "accept": True}], cards)
    assert a in draft.retire and draft.find(b).amend.startswith(f"Juntado de {a}")
    apply_ops(draft, [{"op": "groom", "ref": c, "accept": "sim"}], cards)
    assert [i.title for i in draft.items if not i.story_id] == ["Parte um", "Parte dois"]
    apply_ops(
        draft,
        [{"op": "groom", "ref": c, "accept": False}, {"op": "groom", "ref": a, "accept": False}],
        cards,
    )
    assert draft.retire == {} and draft.items == []
    assert report.changes == [f"{a} junta-se a {b}"]
    # a card another one depends on is not touched
    po.set_dependencies(b, [a])
    draft.grooming[0].accepted = None
    report = apply_ops(draft, [{"op": "groom", "ref": a, "accept": True}], _cards(ctx))
    assert a not in draft.retire and "depende" in report.ignored[0]


def _meeting_script(verdicts: list[dict[str, Any]], master: dict[str, bool], seen: dict):
    def script(model: str, messages: list[Message], tools: Any) -> Any:
        role = role_of(messages)
        if role == "product_owner" and "Groom the backlog" in messages[0].content:
            seen.setdefault("groom", []).append(messages[1].content)
            return json.dumps({"reply": "Revisei o backlog.", "cards": verdicts})
        if role == "master" and "second pair of eyes" in messages[0].content:
            seen.setdefault("confirm", []).append(messages[-1].content)
            return json.dumps(
                {
                    "decisions": [
                        {"ref": r, "confirm": ok, "reason": "ainda pode valer" if not ok else "ok"}
                        for r, ok in master.items()
                    ]
                }
            )
        if role == "product_owner" and "rank the backlog" in messages[0].content:
            seen.setdefault("rerank", []).append(messages[-1].content)
        return dry_run_script(model, messages, tools)

    return script


async def test_the_meeting_grooms_the_backlog_before_the_proposal(factory: Factory):  # noqa: F811
    seen: dict[str, list[str]] = {}
    ctx = make_ctx(factory)
    po = ProductOwnerAgent(ctx)
    k1 = po.add_item("[Oportunidade] criar os documentos de decisão", origin="kaizen").story_id
    k2 = po.add_item("[Bug] o teste do cache lê um arquivo velho", origin="kaizen").story_id
    f1 = po.add_item("Trocar o teste do cache por um de comportamento").story_id
    f2 = po.add_item("Exportar o placar").story_id
    f3 = po.add_item("Álbum e carcaças da edição colecionador").story_id
    verdicts = [
        {"ref": k1, "verdict": "retire", "reason": "Pede o oposto de um card mais novo."},
        {"ref": k2, "verdict": "merge", "into": f1, "reason": "O card do fundador já cobre."},
        {"ref": f2, "verdict": "retire", "reason": "O placar já é exportado."},
        {
            "ref": f3,
            "verdict": "split",
            "parts": [
                {"title": "Adicionar o álbum", "description": "álbum"},
                {"title": "Adicionar as carcaças", "description": "carcaças"},
            ],
            "reason": "São duas entregas.",
        },
    ]
    ctx = make_ctx(factory, _meeting_script(verdicts, {k1: True, k2: False}, seen))
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.MEETING)
    await chats.say(conv.id, "Quero o placar exportado neste sprint")
    await chats.propose(conv.id)
    conv = chats.board.require(conv.id)
    # every change waits for the founder, the factory's cards too: nobody confirms for them
    # (SP-027, finding 120: SF-029 and SF-018 were cancelled for false reasons)
    assert len(seen["groom"]) == 1 and "confirm" not in seen
    groom_turn = next(t for t in conv.turns if any("Para você confirmar" in c for c in t.changes))
    assert any(c.startswith(f"Para você confirmar: {k1}") for c in groom_turn.changes)
    assert conv.draft.retire == {}
    waiting = {g.ref: g for g in conv.draft.grooming if g.accepted is None}
    assert set(waiting) == {k1, k2, f2, f3}
    # the founder accepts the retirement, the split and the merge, keeps the founder's card
    chats.edit(
        conv.id,
        [
            {"op": "groom", "ref": k1, "accept": True},
            {"op": "groom", "ref": f3, "accept": True},
            {"op": "groom", "ref": k2, "accept": True},
            {"op": "groom", "ref": f2, "accept": False},
        ],
    )
    await chats.propose(conv.id)  # a second proposal does not groom again
    assert len(seen["groom"]) == 1
    await chats.commit(conv.id)
    rows = {r["id"]: r for r in ctx.store.list_stories(ctx.slug)}
    outcome = {sid: rows[sid]["state"]["extra"].get("outcome", {}).get("kind") for sid in rows}
    assert rows[k1]["stage"] == "CANCELLED" and outcome[k1] == "retired"
    assert outcome[k2] == "merged" and rows[k2]["state"]["extra"]["outcome"]["into"] == f1
    assert outcome[f3] == "split" and rows[f2]["stage"] == "BACKLOG"
    titles = {r["title"] for r in rows.values() if r["stage"] == "BACKLOG"}
    assert {"Adicionar o álbum", "Adicionar as carcaças"} <= titles
    amended = rows[f1]["state"]["extra"].get("amended") or []
    assert amended and k2 in amended[0]["text"]
    assert "Where the product is going" in seen["rerank"][-1]
    await ctx.aclose()


async def test_a_meeting_about_the_running_sprint_does_not_groom(factory: Factory):  # noqa: F811
    from loompa.agents import MasterAgent
    from loompa.conversations import MeetingMode

    seen: dict[str, list[str]] = {}
    ctx = make_ctx(factory, _meeting_script([], {}, seen))
    po = ProductOwnerAgent(ctx)
    a = po.add_item("Alfa").story_id
    po.add_item("[Bug] x", origin="kaizen")
    MasterAgent(ctx).start_sprint([a])
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.MEETING)
    chats.choose(conv.id, MeetingMode.CURRENT)
    chats.edit(conv.id, [{"op": "update", "ref": "S-002", "in_sprint": True}])
    await chats.propose(conv.id)
    assert "groom" not in seen
    await ctx.aclose()


def test_keeping_a_card_the_master_confirmed_undoes_the_whole_change(factory: Factory):  # noqa: F811
    """The draft's "manter" (unretire) on a split card takes its new parts out too."""
    from loompa.conversations import GroomProposal

    ctx = make_ctx(factory)
    a = ProductOwnerAgent(ctx).add_item("[Bug] duas coisas", origin="kaizen").story_id
    draft = Draft(
        grooming=[GroomProposal(ref=a, action="split", parts=[{"title": "Um"}, {"title": "Dois"}])]
    )
    cards = _cards(ctx)
    apply_ops(draft, [{"op": "groom", "ref": a, "accept": True}], cards)
    assert len(draft.items) == 2 and a in draft.retire
    apply_ops(draft, [{"op": "unretire", "ref": a}], cards)
    assert draft.items == [] and draft.retire == {} and draft.grooming[0].accepted is False


async def test_a_model_turn_cannot_cancel_a_card_or_accept_a_clean_up(factory: Factory):  # noqa: F811
    """tamagotchi C-073 (SP-027, finding 120): "pode registrar essa dependência e fechar" came back
    as accepted clean-ups, and the commit cancelled SF-029 and SF-018 the founder never agreed to."""
    from loompa.conversations import GroomProposal, apply_ops

    ctx = make_ctx(factory)
    po = ProductOwnerAgent(ctx)
    k1 = po.add_item("[Oportunidade] Empacotar o PWA como TWA", origin="kaizen").story_id
    k2 = po.add_item("[Oportunidade] Critério de guarda nos destinos", origin="kaizen").story_id
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.MEETING)
    draft = conv.draft
    draft.grooming.append(GroomProposal(ref=k1, action="retire", reason="já entregue", founder=True))
    report = apply_ops(
        draft,
        [{"op": "groom", "ref": k1, "accept": True}, {"op": "retire", "ref": k2, "reason": "x"}],
        chats.board.cards(),
        by_model=True,
    )
    assert draft.retire == {} and report.ignored
    assert {g.ref for g in draft.grooming if g.accepted is None} == {k1, k2}
    apply_ops(draft, [{"op": "groom", "ref": k2, "accept": True}], chats.board.cards())
    assert set(draft.retire) == {k2}  # the founder's own click does
    await ctx.aclose()


async def test_a_card_a_meeting_retired_comes_back_in_the_next(factory: Factory):  # noqa: F811
    """SP-027 (finding 121): SF-018 and SF-029, cancelled by mistake, had no way back; SF-018
    was filed again as SF-035 and SF-029's criterion lived on only in a chat."""
    ctx = make_ctx(factory)
    po = ProductOwnerAgent(ctx)
    sid = po.add_item("[Oportunidade] Empacotar o PWA como TWA", origin="kaizen").story_id
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.MEETING)
    chats.edit(conv.id, [{"op": "retire", "ref": sid, "reason": "já entregue"}])
    await chats.commit(conv.id)
    assert ctx.store.get_story(sid)["stage"] == "CANCELLED"
    conv = chats.open(ConversationKind.MEETING)
    chats.edit(conv.id, [{"op": "restore", "ref": sid}])
    result = await chats.commit(conv.id)
    row = ctx.store.get_story(sid)
    assert row["stage"] == "BACKLOG" and "outcome" not in row["state"]["extra"]
    assert result.restored == [sid]
    await ctx.aclose()


def _card_with_work(ctx, title: str) -> str:
    """A backlog card whose own branch holds a commit, as one sent back from a sprint."""
    from conftest import git
    from loompa.engine.state import StoryState

    sid = ProductOwnerAgent(ctx).add_item(title).story_id
    wt = ctx.worktrees.create(sid, title=title)
    (wt.path / "trabalho.txt").write_text("feito\n")
    git("add", ".", cwd=wt.path)
    git("commit", "-qm", "feat: trabalho", cwd=wt.path)
    row = ctx.store.get_story(sid)
    state = StoryState.from_row(row)
    state.commits = ["abc1234"]
    ctx.store.update_story(sid, state=state.model_dump(mode="json"))
    return sid


async def test_a_card_whose_branch_is_on_todays_base_goes_on_instead_of_a_copy(factory: Factory):  # noqa: F811
    """SF-030B (SP-028, 23/10): 16 commits on the current main, restarted from zero as SF-030C."""
    from conftest import git

    ctx = make_ctx(factory)
    po = ProductOwnerAgent(ctx)
    sid = _card_with_work(ctx, "Camada de retorno")
    assert po.backlog.admit(sid)
    row = ctx.store.get_story(sid)
    assert row["stage"] == "DEV" and row["state"]["phase"] == "dev"
    assert not [r for r in ctx.store.list_stories(ctx.slug) if r["id"].startswith(f"{sid}B")]
    # once a delivery lands on the base, the old work is a copy's to redo (ADR-0064 §5)
    other = _card_with_work(ctx, "Outra")
    (factory.root / "base.txt").write_text("nova entrega\n")
    git("add", ".", cwd=factory.root)
    git("commit", "-qm", "feat: entrega", cwd=factory.root)
    po.backlog.admit(other)
    assert ctx.store.get_story(other)["stage"] == "CANCELLED"
    await ctx.aclose()


async def test_a_restart_nothing_ran_on_is_undone_by_a_meeting(factory: Factory):  # noqa: F811
    ctx = make_ctx(factory)
    po = ProductOwnerAgent(ctx)
    sid = _card_with_work(ctx, "Camada de retorno")
    copy = po.restart_as_copy(sid, "teste")
    po.backlog.admit(copy)
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.MEETING)
    chats.edit(conv.id, [{"op": "restore", "ref": sid}])
    result = await chats.commit(conv.id)
    assert result.restored == [sid]
    assert ctx.store.get_story(copy)["stage"] == "CANCELLED"
    assert ctx.store.get_story(sid)["stage"] == "DEV"  # back where it stopped, its branch kept
    await ctx.aclose()


async def test_a_restart_leaves_a_standard_note_and_the_card_points_at_its_copy(factory: Factory):  # noqa: F811
    """SF-036 (SP-033, 28/10) left the sprint as SF-036B and nothing said so: the inbox gets a
    note, and the board's card names the copy (hover lights it up)."""
    from loompa.dashboard.app import _story_card

    ctx = make_ctx(factory)
    po = ProductOwnerAgent(ctx)
    sid = _card_with_work(ctx, "Camada de retorno")
    copy = po.restart_as_copy(sid, "o trabalho anterior ficou sobre uma base antiga")
    notes = [m for m in ctx.store.list_messages(ctx.slug) if m.kind.value == "info"]
    assert any(sid in m.context and copy in m.context for m in notes)
    card = _story_card(ctx.store.get_story(sid))
    assert card["stage"] == "CANCELLED"
    assert card["outcome"]["kind"] == "restarted" and card["outcome"]["ids"] == [copy]
    await ctx.aclose()


async def test_a_card_cancelled_with_no_work_comes_back(factory: Factory):  # noqa: F811
    """SF-034 (SP-028, 23/10) was cancelled by a "leave this part out" answer; a meeting brings
    it back. A card with work of its own cancelled outright stays cancelled."""
    from loompa.engine.state import Stage

    ctx = make_ctx(factory)
    po = ProductOwnerAgent(ctx)
    sid = po.add_item("Status de cuidado no fim de jogo").story_id
    po.set_status(sid, Stage.CANCELLED)
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.MEETING)
    chats.edit(conv.id, [{"op": "restore", "ref": sid}])
    assert (await chats.commit(conv.id)).restored == [sid]
    assert ctx.store.get_story(sid)["stage"] == "BACKLOG"
    worked = _card_with_work(ctx, "Outra")
    po.set_status(worked, Stage.CANCELLED)
    conv = chats.open(ConversationKind.MEETING)
    chats.edit(conv.id, [{"op": "restore", "ref": worked}])
    assert (await chats.commit(conv.id)).restored == []
    await ctx.aclose()


async def test_a_sprint_card_cancelled_by_mistake_goes_back_to_work(factory: Factory):  # noqa: F811
    """SF-034 (SP-028, 24/10): restored, it stayed in the backlog: it was still a member of the
    running sprint, so the meeting had nothing to join and nothing admitted it."""
    from loompa.agents import MasterAgent
    from loompa.conversations import MeetingMode
    from loompa.engine.state import Stage

    ctx = make_ctx(factory)
    po = ProductOwnerAgent(ctx)
    sid = po.add_item("Status de cuidado no fim de jogo").story_id
    MasterAgent(ctx).start_sprint([sid])
    po.set_status(sid, Stage.CANCELLED)
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.MEETING)
    chats.choose(conv.id, MeetingMode.CURRENT)
    chats.edit(conv.id, [{"op": "restore", "ref": sid}])
    await chats.commit(conv.id)
    assert ctx.store.get_story(sid)["stage"] == "SPEC"
    await ctx.aclose()


async def test_a_restored_card_with_its_spec_goes_on_at_the_review(factory: Factory):  # noqa: F811
    """Finding 140 (SP-028): SF-034 came back with its spec and the founder's answers and was
    readmitted at intake, which wrote the spec again and asked the same questions."""
    from loompa.engine.state import Stage, StoryState
    from loompa.speckit import story_dir

    ctx = make_ctx(factory)
    po = ProductOwnerAgent(ctx)
    sid = po.add_item("Status de cuidado no fim de jogo").story_id
    state = StoryState.from_row(ctx.store.get_story(sid))
    state.spec_ready, state.route = True, ["intake", "spec", "spec_review", "plan", "dev"]
    state.founder_notes = ["deixar o presente de fora"]
    ctx.store.update_story(sid, state=state.model_dump(mode="json"))
    paths = story_dir(ctx.root, sid)
    paths.root.mkdir(parents=True, exist_ok=True)
    paths.spec.write_text("# spec\n", encoding="utf-8")
    po.set_status(sid, Stage.CANCELLED)
    po.restore(sid)
    assert po.backlog.admit(sid)
    after = StoryState.from_row(ctx.store.get_story(sid))
    assert after.phase == "spec_review" and after.founder_notes == ["deixar o presente de fora"]

    other = po.add_item("Sem spec ainda").story_id  # nothing written: intake as before
    assert po.backlog.admit(other)
    assert StoryState.from_row(ctx.store.get_story(other)).phase == "intake"
    await ctx.aclose()


async def test_grooming_sees_the_sprint_cards_a_waiting_card_depends_on(factory: Factory):  # noqa: F811
    # SP-028, finding 146: SF-034 was in the sprint draft, left out of the judging, and the
    # Product Owner told the founder SF-033's prerequisite was not in the backlog
    seen: dict[str, list[str]] = {}
    ctx = make_ctx(factory, _meeting_script([], {}, seen))
    po = ProductOwnerAgent(ctx)
    base = po.add_item("Decidir o status de cuidado no fim de jogo").story_id
    later = po.add_item("Cenas de despedida").story_id
    po.add_item("Exportar o placar")
    po.set_dependencies(later, [base])
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.MEETING)
    chats.edit(conv.id, [{"op": "update", "ref": base, "in_sprint": True}])
    conv = chats.board.require(conv.id)
    await ProductOwnerAgent(ctx).groom(conv)
    user = seen["groom"][0]
    waiting, sprint = user.split("## Already in the sprint draft")
    assert f"### {base}" not in waiting and f"depends on {base}" in waiting
    assert f"- {base} · Decidir o status" in sprint.split("##")[0]
    await ctx.aclose()


def test_the_meeting_puts_a_card_in_an_epic_and_the_draft_counts_them():
    """Plan 23.1 (findings 203, 207, 247): the Product Owner said "4 of 4 in E-004" with no way
    to put a card in an epic, and the epic stayed empty."""
    from loompa.conversations import OpenCard, render_draft

    cards = {
        "SF-011": OpenCard(id="SF-011", title="Grade", stage="BACKLOG", priority=2),
        "SF-012": OpenCard(id="SF-012", title="Tocar", stage="BACKLOG", priority=2, epic_id="E-003"),
    }
    draft = Draft()
    ops = [
        {"op": "update", "ref": "SF-011", "in_sprint": True, "epic_id": "e-002"},
        {"op": "update", "ref": "SF-012", "in_sprint": True},
        {"op": "update", "ref": "SF-012", "epic_id": "quatro"},
    ]
    report = apply_ops(draft, ops, cards, origin="product_owner", by_model=True)
    assert draft.relink["SF-011"]["epic_id"] == "E-002"
    assert "SF-012" not in draft.relink and any("não é um épico" in i for i in report.ignored)
    text = render_draft(draft)
    assert "SF-011 · P2 · IN SPRINT · existing backlog card · epic E-002" in text
    assert "per epic (counted in code; quote these numbers): E-002: 1; E-003: 1" in text


def test_a_card_the_founder_kept_is_not_groomed_again_until_its_text_changes(factory):  # noqa: F811
    """Plan 23.2 (SP-036, finding 229): C-111 proposed retiring SR-009, refused in C-110."""
    ctx = make_ctx(factory)
    po = ProductOwnerAgent(ctx)
    sid = po.add_item("PWA no aparelho", "testar no celular").story_id
    assert not po.kept_by_founder(sid)
    po.remember_kept(sid, "retire")
    assert po.kept_by_founder(sid)
    po.set_priority(sid, 1)  # a rerank does not count as a change
    assert po.kept_by_founder(sid)
    ctx.store.update_story(sid, description="testar no celular e no tablet")
    assert not po.kept_by_founder(sid)
