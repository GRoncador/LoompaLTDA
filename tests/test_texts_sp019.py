"""Words to the founder and who hosts each conversation (tamagotchi SP-019, 15/10). No network."""

from __future__ import annotations

import json

from loompa.agents import Conversations
from loompa.agents.brainstorm import _names_files
from loompa.conversations import ConversationKind, Draft, apply_ops
from loompa.engine.graph import UNFINISHED_EXECUTIVE, _honest
from loompa.engine.state import StoryState
from loompa.sprint_report import _n
from test_conversations import idea
from test_engine import factory, make_ctx  # noqa: F401


def test_the_sprint_goal_is_cut_at_a_word_with_room():
    draft = Draft()
    goal = (
        "Sprint de tipos variados: "
        + "apelido, privacidade, segurança da página e manutenção " * 12
    )
    apply_ops(draft, [{"op": "goal", "text": goal}], {})
    assert len(draft.goal) <= 400 and draft.goal.endswith("…") and " manute…" not in draft.goal


def test_counts_agree_in_number():
    assert _n(1, "cancelada", "canceladas") == "1 cancelada"
    assert _n(2, "cancelada", "canceladas") == "2 canceladas"


def test_an_opinion_naming_files_is_sent_for_a_plain_rewrite():
    named = {
        "summary": "Mover o registro de index.html para src/casca.js",
        "attention": ["tests/casca_body_scripts.test.js fixa o script"],
    }
    assert _names_files(named)
    assert not _names_files({"summary": "Mover o registro do service worker para o módulo do jogo"})


def test_the_founder_hears_of_the_senior_model_only_when_it_tried():
    state = StoryState(story_id="SF-010", title="t")
    assert "especialista sênior" not in _honest(UNFINISHED_EXECUTIVE, state)
    state.current_tier = "tier1"
    assert "especialista sênior" in _honest(UNFINISHED_EXECUTIVE, state)


async def test_the_brainstorm_is_hosted_by_the_product_manager(factory):  # noqa: F811
    ctx = make_ctx(factory, dry_run=True)
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.BRAINSTORM)
    await chats.say(conv.id, "Como melhorar o onboarding?")
    conv = chats.board.require(conv.id)
    assert conv.turns[1].name == "Product Manager Loompa" and conv.draft.items
    await ctx.aclose()


async def test_an_answer_to_the_po_in_a_meeting_goes_straight_back_to_the_po(factory):  # noqa: F811
    from loompa.agents.dryrun import dry_run_script, role_of

    seen: list[str] = []

    def script(model, messages, tools):
        role = role_of(messages)
        seen.append(role)
        if role == "master" and "Sprint Meeting" in messages[0].content:
            return json.dumps({"reply": "Anotei.", "ops": [idea("Importar extrato")]})
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.MEETING)
    await chats.say(conv.id, "Quero importar extratos")
    conv = chats.board.require(conv.id)
    conv.turns[-1].name, conv.turns[-1].text = "Product Owner Loompa", "Entra a SF-001 agora?"
    chats.board.save(conv)
    seen.clear()
    await chats.say(conv.id, "Sim, entra")
    assert "master" not in seen and "product_owner" in seen
    await ctx.aclose()
