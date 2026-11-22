"""S-001, finding 349: the founder's word to a story that has no open note."""

from __future__ import annotations

import pytest

from loompa import founder_word
from loompa.comms import FounderAnswer
from loompa.engine import Scheduler, load_state
from loompa.engine.state import Stage
from test_engine import factory, make_ctx, seed_story  # noqa: F401


async def test_a_word_stops_the_story_at_its_next_step_and_is_read_for_the_founder(factory):  # noqa: F811
    ctx = make_ctx(factory)
    sid = seed_story(ctx, "Ajustar o andamento")
    founder_word.leave(ctx, sid, "A velocidade é em porcentagem, de 25% a 100%.")
    founder_word.leave(ctx, sid, "Passo de 5%.")
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    assert state.stage == Stage.AWAITING_FOUNDER and state.resume_phase == "intake"
    msg = ctx.store.get_message(state.blocked_message_id)
    assert msg.title == "Sua orientação para esta história"
    assert "de 25% a 100%. Passo de 5%." in " ".join(msg.context.split())
    assert msg.executive_audit() == []
    assert (msg.instruction or {}).get("text", "").endswith("Passo de 5%.")  # the Master read it
    assert founder_word.waiting(ctx, sid) == ""  # read once
    await Scheduler(ctx).aanswer(msg.id, FounderAnswer(option_key=founder_word.GO_ON))
    state = load_state(ctx, sid)
    assert state.stage != Stage.AWAITING_FOUNDER or state.blocked_message_id != msg.id
    # the note's own option carries the word, not its label
    assert state.founder_notes[-1].endswith("de 25% a 100%.\nPasso de 5%.")
    assert founder_word.STATE_KEY not in state.extra
    await ctx.aclose()


def test_a_word_is_refused_where_a_note_or_a_meeting_is_the_way(factory):  # noqa: F811
    ctx = make_ctx(factory)
    from loompa.agents.product_owner import ProductOwnerAgent

    waiting = ProductOwnerAgent(ctx).add_item("No backlog", "").story_id
    with pytest.raises(founder_word.WordRefused, match="backlog"):
        founder_word.leave(ctx, waiting, "mude isto")
    with pytest.raises(founder_word.WordRefused, match="Escreva"):
        founder_word.leave(ctx, waiting, " ")
    with pytest.raises(founder_word.WordRefused, match="Não achei"):
        founder_word.leave(ctx, "SF-999", "mude isto")
