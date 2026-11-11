"""ADR-0085: how the Worker's tasks of one story share what they read, as a live A/B.

SP-043 (tamagotchi, 08/11): 76 of the Worker's 295 reads were of lines it had read, unchanged, in
an earlier task of the same story: each task opened a new conversation. `chain` goes on from the
last finished pass's conversation; `handoff` opens a new one already holding the files the story
changed. Both are off until the founder turns one on (`loompa prompts ab on worker.context ...`).
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from loompa import prompt_ab
from loompa.aci import ACI
from loompa.agents.loopguard import REPEAT_PREFIX, LoopGuard
from loompa.agents.preload import STORY_FILES_HEADING, story_files
from loompa.config.schema import PromptAB
from loompa.config.store import default_config
from loompa.engine.scheduler import Scheduler
from loompa.engine.state import StoryState
from loompa.factory import Factory
from loompa.llm import Message, ToolCall
from test_speed import factory, run_story  # noqa: F401


def _read(aci: ACI, path: str, cid: str) -> list[Message]:
    call = ToolCall(cid, "read_file", {"path": path})
    return [
        Message("assistant", "", tool_calls=[call]),
        Message("tool", aci.read_now(path), tool_call_id=cid, name="read_file"),
    ]


def test_a_carried_read_counts_only_while_the_file_is_as_it_was_read(tmp_path: Path):
    (tmp_path / "a.js").write_text("export const a = 1;\n")
    (tmp_path / "b.js").write_text("export const b = 2;\n")
    aci = ACI(tmp_path)
    history = [Message("system", "s"), Message("user", "u"), *_read(aci, "a.js", "r1"),
               *_read(aci, "b.js", "r2")]
    (tmp_path / "b.js").write_text("export const b = 3;\n")  # changed after it was read
    aci.begin_task()
    guard = LoopGuard(aci)
    assert guard.adopt(history) == 1
    hit = guard.before("read_file", {"path": "a.js"})
    assert hit is not None and hit.output.startswith(REPEAT_PREFIX)
    assert guard.before("read_file", {"path": "b.js"}) is None  # stale: read again
    assert "a.js" in aci._known and "b.js" not in aci._known  # editing b.js needs a read
    # a result the compaction pruned is no longer in the history: not adopted
    history[3].content = "[pruned] earlier read_file result (40 chars) …"
    assert LoopGuard(aci).adopt(history) == 0


def test_a_file_the_conversation_wrote_whole_may_be_edited_while_it_is_still_that_text(
    tmp_path: Path,
):
    """A task's follow-up goes on in its conversation: the test file it wrote there is in the
    history whole, so it is not read again before it is cut, unless it changed since."""
    aci = ACI(tmp_path)
    history = [Message("system", "s"), Message("user", "u")]
    for cid, name, text in (("w1", "a.test.js", "it('a', () => {});\n"), ("w2", "b.test.js", "x\n")):
        (tmp_path / name).write_text(text)
        call = ToolCall(cid, "write_file", {"path": name, "content": text})
        history += [Message("assistant", "", tool_calls=[call]),
                    Message("tool", f"created: {name}", tool_call_id=cid, name="write_file")]
    (tmp_path / "b.test.js").write_text("y\n")  # changed after it was written
    aci.begin_task()
    assert LoopGuard(aci).adopt(history) == 0  # no read adopted, only what was written
    assert "a.test.js" in aci._known and "b.test.js" not in aci._known


def test_the_handoff_brings_the_files_the_story_changed_whole_and_once(tmp_path: Path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "jogo.js").write_text("export function jogar() {}\n")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "jogo.test.js").write_text("// testes\n")
    stat = (
        " src/jogo.js           | 12 ++++\n"
        " tests/jogo.test.js    | 30 ++++++\n"
        " .../muito/longo/x.js  |  2 +\n"
        " 3 files changed, 44 insertions(+)\n"
    )
    guard = LoopGuard(ACI(tmp_path))
    out = story_files(stat, guard, skip="### src/jogo.js\n```\n...")
    assert out.startswith(f"\n{STORY_FILES_HEADING}\n")
    assert "### tests/jogo.test.js" in out and "### src/jogo.js" not in out
    assert ".../muito" not in out
    hit = guard.before("read_file", {"path": "tests/jogo.test.js"})  # registered with the guard
    assert hit is not None and hit.output.startswith(REPEAT_PREFIX)
    assert story_files("", guard) == ""


def test_the_context_arm_is_drawn_like_a_prompt_arm_and_is_empty_when_off():
    emitted: list[tuple[str, dict]] = []
    config = default_config()
    ctx = SimpleNamespace(config=config, emit=lambda kind, **kw: emitted.append((kind, kw)))
    state = StoryState(story_id="S-1", title="t")
    assert prompt_ab.behaviour_arm(ctx, state, prompt_ab.CONTEXT_KEY) == ""
    config.schedule.prompt_ab = [PromptAB(prompt="worker.context", variant="chain", share=1.0)]
    assert prompt_ab.behaviour_arm(ctx, state, prompt_ab.CONTEXT_KEY) == "chain"
    assert [k for k, _ in emitted] == ["prompt.ab"]
    config.schedule.prompt_ab = [PromptAB(prompt="worker.context", variant="chain", share=0.0)]
    other = StoryState(story_id="S-2", title="t")
    assert prompt_ab.behaviour_arm(ctx, other, prompt_ab.CONTEXT_KEY) == ""  # the control


def _reads_then_done(msgs: list[Message]) -> list[ToolCall]:
    """Each pass reads the product file once, then calls `done`."""
    if msgs[-1].role == "user":
        return [ToolCall(f"r{len(msgs)}", "read_file", {"path": "app/calc.py"})]
    return [ToolCall(f"d{len(msgs)}", "done", {"summary": "pronto"})]


async def test_in_the_chain_arm_the_next_task_goes_on_from_the_last_one(factory: Factory):  # noqa: F811
    factory.config.schedule.prompt_ab = [
        PromptAB(prompt="worker.context", variant="chain", share=1.0)
    ]
    ctx, sid, prompts = run_story(factory, _reads_then_done)
    await Scheduler(ctx).run(until_idle=True)
    events = [e for e in ctx.store.events_since(0, limit=5000) if e["story_id"] == sid]
    contexts = [e["payload"] for e in events if e["type"] == "worker.context"]
    assert contexts and {c["arm"] for c in contexts} == {"chain"}
    # the task's own self-check goes on in its conversation whatever the arm (TASK_PASS_KEY)
    assert not contexts[0]["chained"] and any(c["chained"] or c["warm"] for c in contexts[1:])
    # the second task's call carries the first task's conversation, and its read of the same
    # unchanged file is answered from it
    went_on = ("Next task of this story", "What the task's checks found")
    chained = [p for p in prompts if any(w in m.content for m in p for w in went_on)]
    assert chained and any("# Task T1" in m.content for m in chained[0])
    assert any(m.role == "tool" and m.content.startswith(REPEAT_PREFIX) for m in chained[-1])
    tasks = [e["payload"] for e in events if e["type"] == "worker.task"]
    assert {t["context_ab"] for t in tasks} == {"chain"} and all("reads" in t for t in tasks)
    await ctx.aclose()


async def test_with_the_experiment_off_every_task_opens_its_own_conversation(factory: Factory):  # noqa: F811
    ctx, sid, prompts = run_story(factory, _reads_then_done)
    await Scheduler(ctx).run(until_idle=True)
    events = [e for e in ctx.store.events_since(0, limit=5000) if e["story_id"] == sid]
    assert not [e for e in events if e["type"] in ("worker.context", "prompt.ab")]
    assert not any("Next task of this story" in m.content for p in prompts for m in p)
    tasks = [e["payload"] for e in events if e["type"] == "worker.task"]
    assert tasks and all(t.get("context_ab") is None for t in tasks)
    await ctx.aclose()
