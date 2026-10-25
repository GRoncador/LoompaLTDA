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
