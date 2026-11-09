"""How much of the spec, plan and checklist the Worker's prompt holds (Wonka, 03/11; SP-043;
founder, 09/11): written to a size at the source, carried whole, and the whole one readable."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from loompa.aci import ACI
from loompa.aci.tools import STORY_DOCS
from loompa.agents import tighten as tighten_mod
from loompa.config.store import default_config
from loompa.engine.state import StoryState
from loompa.speckit.artifacts import (
    PLAN_FOR_BUILDING,
    ROOM_FACTOR,
    fit_for_worker,
    plan_room,
    spec_room,
)
from test_speed import factory  # noqa: F401


def test_a_readers_room_follows_the_size_the_document_is_written_to():
    """Founder, 09/11: one number, not two that do not know each other."""
    sched = default_config().schedule
    assert plan_room(sched) == int(sched.plan_max_chars * ROOM_FACTOR)
    assert spec_room(sched) == int(sched.spec_max_chars * ROOM_FACTOR)
    sched.plan_max_chars = 30_000
    assert plan_room(sched) == 45_000  # the factory's own size moves its readers' room
    plan = "# Plano\n\n" + "".join(f"## Seção {i}\n" + "linha do plano\n" * 70 for i in range(16))
    assert fit_for_worker(plan, plan_room(default_config().schedule), PLAN_FOR_BUILDING) == plan


def test_a_document_still_cut_is_marked_and_readable_whole():
    from loompa import cuts

    plan = "# Plano\n\n## Abordagem\n" + "a\n" * 300 + "## Riscos\n" + "r\n" * 30_000
    room = plan_room(default_config().schedule)
    out = fit_for_worker(plan, room, PLAN_FOR_BUILDING)
    assert len(out) <= room and cuts.cited(out)
    doc = out.split('read_document("')[1].split('"')[0]
    assert cuts.whole(doc) == plan


async def test_the_storys_documents_are_readable_and_never_written_from_a_task(tmp_path: Path):
    """They live with the factory, outside the worktree: a Worker given a cut plan searched the
    repository for the rest and read an older story's tasks.md instead (SP-043)."""
    work, docs = tmp_path / "wt", tmp_path / "specs"
    work.mkdir()
    docs.mkdir()
    (docs / "plan.md").write_text("# Plano\n\n## Abordagem\nfazer X\n")
    aci = ACI(work)
    aci.story_docs = {f"{STORY_DOCS}plan.md": docs / "plan.md"}
    out = (await aci.call("read_file", {"path": ".loompa-story/plan.md"})).output
    assert out.startswith(".loompa-story/plan.md [1-4 of 4]") and "fazer X" in out
    assert aci.fingerprint(".loompa-story/plan.md")[0] == ".loompa-story/plan.md"
    for name, args in (
        ("write_file", {"path": ".loompa-story/plan.md", "content": "outro"}),
        ("edit_file", {"path": ".loompa-story/plan.md", "old": "fazer X", "new": "fazer Y"}),
    ):
        res = await aci.call(name, args)
        assert not res.ok and "kept by the factory" in res.output
    assert (docs / "plan.md").read_text().endswith("fazer X\n")
    res = await aci.call("read_file", {"path": ".loompa-story/spec.md"})  # not this story's
    assert not res.ok and "plan.md" in res.output


def test_the_factory_gives_a_story_aci_its_documents(tmp_path: Path):
    from loompa.engine.context import EngineContext

    folder = tmp_path / ".loompa" / "specs" / "S-1"
    folder.mkdir(parents=True)
    for name in ("spec.md", "plan.md", "tasks.md"):
        (folder / name).write_text(f"# {name}\n")
    ctx = SimpleNamespace(config=default_config(), factory=SimpleNamespace(root=tmp_path))
    aci = EngineContext.aci_for(ctx, tmp_path, story="S-1")
    assert sorted(aci.story_docs) == [f"{STORY_DOCS}{n}" for n in ("plan.md", "spec.md", "tasks.md")]
    assert EngineContext.aci_for(ctx, tmp_path).story_docs == {}


class _Author:
    display, language = "Architect Loompa", "pt-BR"

    def __init__(self, answer):
        self.answer, self.asked = answer, []

    async def ask_json(self, system, user, **kw):
        self.asked.append((system, user, kw))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


async def test_tightening_keeps_only_well_formed_fields_and_never_fails_the_story():
    state = StoryState(story_id="S-1", title="t")
    fields = {"approach": "texto longo", "risks": ["r1", "r2"], "impact": "i"}
    author = _Author({"approach": "curto", "risks": "not a list", "impact": "", "extra": 1})
    out = await tighten_mod.tighten(
        author, state, doc="plan", size=25_000, limit=20_000, fields=fields, task="architect.plan"
    )
    assert out == {"approach": "curto"}
    system, user, kw = author.asked[0]
    assert "25,000" in system and "20,000" in system and "pt-BR" in system
    assert system.rstrip().endswith("Write the text in pt-BR.") and "data written earlier" in system
    assert '"texto longo"' in user and kw["task"] == "architect.plan"
    failing = _Author(RuntimeError("provider down"))
    assert await tighten_mod.tighten(
        failing, state, doc="plan", size=1, limit=0, fields=fields, task=None
    ) == {}


@pytest.mark.parametrize("doc,limit", [("plan", 20_000), ("spec", 16_000)])
def test_the_authors_hear_the_size_in_their_prompt(doc, limit):
    rule = tighten_mod.size_rule(doc, limit)
    assert f"whole {doc} within about {limit:,} characters" in rule


async def test_a_long_plan_and_spec_are_tightened_once_and_the_story_goes_on(factory):  # noqa: F811
    from loompa.engine.scheduler import Scheduler
    from loompa.llm import ToolCall
    from test_speed import run_story

    # the dry run writes a 750-character plan and a 580-character spec: limits under them
    # (below what the config accepts, set here only to make it fire)
    factory.config.schedule.plan_max_chars = 400
    factory.config.schedule.spec_max_chars = 400
    ctx, sid, prompts = run_story(
        factory, lambda msgs: [ToolCall(f"d{len(msgs)}", "done", {"summary": "pronto"})]
    )
    await Scheduler(ctx).run(until_idle=True)
    events = [e for e in ctx.store.events_since(0, limit=5000) if e["story_id"] == sid]
    kinds = [e["type"] for e in events]
    # the dry run cannot write a shorter one: each is asked once, kept as it was, and the story
    # goes on to be built
    assert kinds.count("plan.tightened") >= 1 and kinds.count("spec.tightened") >= 1
    for e in events:
        if e["type"] in ("plan.tightened", "spec.tightened"):
            assert e["payload"]["after"] <= e["payload"]["before"]
    assert "worker.task" in kinds and prompts
    # the Worker's prompt carries the size rule nowhere, and the authors' prompts do
    assert not any("Size: write the whole" in m.content for p in prompts for m in p)
    await ctx.aclose()
