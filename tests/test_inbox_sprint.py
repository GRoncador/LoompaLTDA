"""A note about a story of a sprint carries the sprint, the same way on every note (25/10)."""

from __future__ import annotations

from loompa.agents import ProductOwnerAgent
from loompa.comms import FounderMessage, MessageKind
from loompa.sprints import SprintBoard, label_sprints
from test_engine import factory, make_ctx  # noqa: F401, F811


def test_a_note_about_a_sprint_story_carries_the_sprint(factory):  # noqa: F811
    ctx = make_ctx(factory)
    board = SprintBoard(ctx.store, ctx.slug)
    sid = ProductOwnerAgent(ctx).add_item("Uma história", "").story_id
    sprint = board.add(sid)
    board.start(sprint.id)
    note = ctx.inbox(FounderMessage(story_id=sid, kind=MessageKind.INFO, title="t", context="c"))
    assert note.sprint_id == sprint.id
    other = ctx.inbox(FounderMessage(story_id="S-9", kind=MessageKind.INFO, title="t", context="c"))
    assert other.sprint_id is None  # not in the sprint
    # an older note, stored before the factory recorded it, is labelled when listed
    old = FounderMessage(story_id=sid, kind=MessageKind.INFO, title="t", context="c")
    assert label_sprints(ctx.store, ctx.slug, [old])[0].sprint_id == sprint.id


def test_a_note_about_a_story_names_it_where_the_title_reads_naturally():
    from loompa.comms.executive import story_title

    assert story_title("Entrega pronta para revisão", "SF-031") == "SF-031 pronta para revisão"
    assert story_title("Custo passou do teto: US$ 5,11", "SF-031") == (
        "Custo de SF-031 passou do teto: US$ 5,11"
    )
    assert story_title("4 perguntas antes das telas", "SF-031") == (
        "4 perguntas antes das telas de SF-031"
    )
    # any other title stays: the inbox shows the id as a tag before it
    assert story_title("Quem corrige o registro", "SF-031") == "Quem corrige o registro"
    assert story_title("SF-031 já mudou", "SF-031") == "SF-031 já mudou"
