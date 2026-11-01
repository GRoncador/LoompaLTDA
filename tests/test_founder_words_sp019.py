"""What the founder says reaches every stage (tamagotchi SP-019, 15/10): a brainstorm card's request
is its own ideas, notes written at the screens reach the criteria before the plan, the screens
message says what the review saw, and answering the Product Owner's question keeps the first OK.
No network."""

from __future__ import annotations

import json
from types import SimpleNamespace

from loompa.agents import Conversations
from loompa.agents.product_owner import _ideas_said
from loompa.comms import FounderAnswer, FounderMessage, MessageKind
from loompa.conversations import ConversationKind, DraftItem
from loompa.engine.design_gate import ALIGN_KEY, apply_design_answer
from loompa.engine.state import BlockedReason, StoryState
from loompa.factory import Factory
from test_conversations import brainstorm_script, idea
from test_design_gate import web  # noqa: F401
from test_engine import factory, make_ctx  # noqa: F401


def test_a_brainstorm_cards_request_is_its_own_ideas_with_the_rest_as_context():
    items = [
        DraftItem(key="D3", title="Página de Privacidade em texto", description="o que guarda"),
        DraftItem(key="D4", title="Botão Apagar meus dados", description="com confirmação"),
    ]
    approved = SimpleNamespace(direction="escrever a Privacidade e nela o botão Apagar")
    text = _ideas_said(items, approved, ["D3"], ["Botão Apagar meus dados"])
    scope, rest = text.split("Other cards", 1)
    assert "Privacidade" in scope and "Apagar" not in scope
    assert "not this card's scope" in rest and "Apagar" in rest


def _design_state(story_id: str = "SF-1") -> StoryState:
    state = StoryState(story_id=story_id, title="Privacidade", acceptance=["Dado X, então Y"])
    state.extra["design"] = {"round": 1}
    state.route = ["spec", "design", "design_review", "plan", "dev"]
    return state


def test_notes_written_at_the_screens_go_to_the_criteria_too(tmp_path):
    ctx = SimpleNamespace(root=tmp_path, emit=lambda *a, **k: None)
    msg = FounderMessage(
        factory="f", story_id="SF-1", kind=MessageKind.DECISION, title="t", context="c"
    )
    state = _design_state()
    state.blocked_reason = BlockedReason.DESIGN
    apply_design_answer(
        ctx, state, msg, FounderAnswer(text="tire os critérios 13 a 16"), "adjust", ""
    )
    assert "13 a 16" in state.extra[ALIGN_KEY]
    state.blocked_reason = BlockedReason.DESIGN_QUESTIONS
    apply_design_answer(ctx, state, msg, FounderAnswer(text="outros perfis não leem"), "answer", "")
    assert "13 a 16" in state.extra[ALIGN_KEY] and "outros perfis" in state.extra[ALIGN_KEY]


async def test_answering_the_product_owners_question_keeps_the_first_ok(factory: Factory):  # noqa: F811
    asked: list[str] = []

    def split(messages) -> str:
        asked.append(messages[-1].content)
        return json.dumps(
            {
                "reply": "• C1 Diário\n\nTraço ou zeros antes de existir dado?",
                "cards": [{"title": "Desenhar o Diário", "kind": "design", "ideas": ["D1"]}],
                "held": [],
            }
        )

    master = {
        "reply": "Anotei.",
        "direction": "Diário do pet",
        "ops": [idea("Diário")],
        "ready": True,
    }
    ctx = make_ctx(factory, brainstorm_script([master], split=split))
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.BRAINSTORM)
    await chats.say(conv.id, "Quero o Diário")
    await chats.approve(conv.id)
    await chats.say(conv.id, "Traço, com um bilhete curto")
    conv = chats.board.require(conv.id)
    assert conv.draft.approved is not None and conv.draft.split  # the first OK stands
    assert len(asked) == 2 and "Traço, com um bilhete curto" in asked[-1]
    assert "Traço, com um bilhete curto" in conv.draft.direction
    result = await chats.commit(conv.id)  # the second OK works at once
    assert result.created
    await ctx.aclose()


async def test_screens_with_problems_the_review_saw_say_so_first_and_can_be_cancelled(web):  # noqa: F811
    from loompa.design import DesignPaths
    from loompa.engine.design_gate import DESIGN_KEY, node_design_review

    ctx = make_ctx(web, dry_run=True)
    folder = DesignPaths.of(ctx.root).round("SF-010", 1)
    folder.mkdir(parents=True)
    manifest = {
        "screens": [],
        "assumptions": [f"premissa longa número {i} " * 6 for i in range(8)],
        "review": {"problems": ["The LCD background is drawn as a checkerboard"], "looked": True},
    }
    (folder / "manifest.json").write_text(json.dumps(manifest))
    state = StoryState(
        story_id="SF-010",
        title="Abertura",
        route=["spec", "design", "design_review", "plan"],
        extra={DESIGN_KEY: {"round": 1}},
    )
    state = await node_design_review(ctx, state)
    msg = ctx.store.get_message(state.blocked_message_id)
    assert 0 < msg.context.index("Atenção") < msg.context.index("O que eu decidi sozinho")
    assert "checkerboard" in msg.context or "quadriculad" in msg.context or "LCD" in msg.context
    options = {o.key: o for o in msg.options}
    assert options["adjust"].recommended and not options["approve"].recommended
    assert "drop" in options
    await ctx.aclose()


def test_screens_approved_against_an_earlier_adjustment_say_so_to_the_criteria(tmp_path):
    """tamagotchi SF-051 (SP-035): round 1 asked for the notice "in the computer's picture", round
    2 kept criterion 7 (no notice on a computer) and said so, the founder approved it, and the
    criteria were rewritten to round 1's words anyway."""
    from loompa.design import DesignPaths, write_json

    ctx = SimpleNamespace(root=tmp_path, emit=lambda *a, **k: None)
    msg = FounderMessage(
        factory="f", story_id="SF-1", kind=MessageKind.DECISION, title="t", context="c"
    )
    state = _design_state()
    state.blocked_reason = BlockedReason.DESIGN
    apply_design_answer(
        ctx, state, msg, FounderAnswer(text="no computador o aviso aparece na foto"), "adjust", ""
    )
    state.extra["design"]["round"] = 2
    kept = "Desenhei o computador SEM o aviso (critério 7)"
    write_json(
        DesignPaths.of(tmp_path).round("SF-1", 2) / "manifest.json",
        {"screens": [], "assumptions": [kept]},
    )
    state.blocked_reason = BlockedReason.DESIGN
    apply_design_answer(ctx, state, msg, FounderAnswer(), "approve", "")
    held = state.extra[ALIGN_KEY]
    assert held.index("no computador") < held.index("the approved choice stands") < held.index(kept)
