"""A correction continues the round it corrects (SP-026, 20/10): the kept conversation is the
cached prefix, the model sees what it read and changes only what came back."""

from __future__ import annotations

from loompa.agents import revision
from loompa.agents.base import LoompaAgent
from loompa.agents.revision import REVISE, Revision
from loompa.engine.graph import node_spec
from loompa.engine.state import StoryState
from loompa.factory import Factory
from loompa.llm import Message, ToolCall
from test_engine import factory, make_ctx  # noqa: F401
from test_tools import scripted_loop


class _Writer(LoompaAgent):
    role = "product"
    display = "Writer"


async def _ask(agent: _Writer, story: StoryState, note: str) -> dict:
    return await agent.ask_json_with_tools(
        "write the spec",
        "the brief",
        agent.explore_tools(),
        story=story,
        revision=Revision("spec", note),
    )


async def test_a_correction_continues_the_round_and_names_what_changed(factory: Factory):  # noqa: F811
    read = [ToolCall("c1", "read_file", {"path": "app/calc.py"})]
    script, seen = scripted_loop([read, '{"v": 1}', '{"v": 2}', '{"v": 3}', '{"v": 4}'])
    ctx = make_ctx(factory, script)
    agent, story = _Writer(ctx), StoryState(story_id="S-1", title="t")

    assert await _ask(agent, story, "") == {"v": 1}
    (factory.root / "app" / "calc.py").write_text("def soma(a, b):\n    return a + b + 0\n")
    assert await _ask(agent, story, "criterion 2 is vague") == {"v": 2}
    sent = seen[-1]
    assert sent[0].content.startswith("write the spec") and sent[1].content == "the brief"
    assert any(m.role == "assistant" and m.content == '{"v": 1}' for m in sent)
    assert any(m.role == "tool" for m in sent)  # what it read is still there
    last = sent[-1].content
    assert last.startswith(REVISE.split("\n", 1)[0]) and "criterion 2 is vague" in last
    assert "app/calc.py" in last  # it changed since the first round read it
    kinds = [e["type"] for e in ctx.store.events_since(0, limit=1000)]
    assert kinds.count("round.continued") == 1

    assert await _ask(agent, story, "still vague") == {"v": 3}  # the second correction continues
    assert await _ask(agent, story, "and again") == {"v": 4}  # then a fresh round
    fresh = seen[-1]
    assert fresh[0].content.startswith("write the spec") and fresh[1].content == "the brief"
    assert len(fresh) == 2
    await ctx.aclose()


async def test_no_note_or_a_new_system_prompt_starts_fresh(factory: Factory):  # noqa: F811
    script, seen = scripted_loop(['{"v": 1}', '{"v": 2}', '{"v": 3}'])
    ctx = make_ctx(factory, script)
    agent, story = _Writer(ctx), StoryState(story_id="S-1", title="t")
    await _ask(agent, story, "")
    await _ask(agent, story, "")  # nothing came back: a first round again
    assert len(seen[-1]) == 2
    await agent.ask_json_with_tools(
        "another prompt",
        "the brief",
        agent.explore_tools(),
        story=story,
        revision=Revision("spec", "x"),
    )
    assert seen[-1][0].content.startswith("another prompt") and len(seen[-1]) == 2
    await ctx.aclose()


def test_the_kept_round_leaves_out_the_out_of_budget_prompt(tmp_path):
    from loompa.agents.base import FINAL_JSON

    msgs = [
        Message("system", "s"),
        Message("user", "u"),
        Message("user", FINAL_JSON),
        Message("assistant", "{}"),
    ]
    revision.save(
        tmp_path,
        "S-1",
        "spec",
        [m for m in msgs if m.content != FINAL_JSON],
        rounds=0,
        files_root=tmp_path,
    )
    saved = revision.resumable(tmp_path, "S-1", "spec", "s")
    assert saved is not None and all(m["content"] != FINAL_JSON for m in saved["messages"])


async def test_the_spec_written_consumes_every_critique_it_read(factory: Factory):  # noqa: F811
    from loompa.agents.dryrun import dry_run_script

    ctx = make_ctx(factory, dry_run_script)
    state = StoryState(story_id="S-1", title="Somar dois números")
    state.handoff.update(spec_review="old review", plan="old blocker", compliance_review="old")
    await node_spec(ctx, state)
    assert not {"spec_review", "plan", "compliance_review", "spec_check"} & set(state.handoff)
    await ctx.aclose()


async def test_a_document_sent_back_is_rewritten_from_the_one_the_review_judged(factory: Factory):  # noqa: F811
    import json as _json

    from loompa.agents.storyteller import DOC_TARGET_KEY, StorytellerAgent

    briefs: list[str] = []

    def script(model, messages, tools):  # noqa: ANN001
        briefs.append(messages[-1].content)
        return _json.dumps(
            {
                "title": "Guia",
                "content": "# Guia\nPasso 1.\nPasso 2.",
                "target_path": "docs/guia.md",
            }
        )

    ctx = make_ctx(factory, script)
    state = StoryState(story_id="SD-1", title="Guia do testador")
    await StorytellerAgent(ctx).write(state)
    assert state.extra[DOC_TARGET_KEY] == "docs/guia.md" and "previous document" not in briefs[-1]
    state.hand_off("o passo 2 está vago", phase="docs_review")
    await StorytellerAgent(ctx).write(state)
    last = briefs[-1]
    assert "Your previous document" in last and "Passo 2." in last
    await ctx.aclose()


async def test_an_amend_sees_what_the_branch_already_holds(factory: Factory):  # noqa: F811
    """SB-012 (SP-026): "T1's files are not in the tree" was re-planned while 811d8f7 had them."""
    import json as _json

    from loompa.agents.architect import ArchitectAgent

    briefs: list[str] = []

    def script(model, messages, tools):  # noqa: ANN001
        briefs.append(messages[1].content)
        return _json.dumps({"files": [], "tasks": [], "drop_tasks": [], "reason": "nada falta"})

    class _Trees:
        def get(self, sid):  # noqa: ANN001
            return object()

        def log(self, wt):  # noqa: ANN001
            return ["811d8f7 test(sb-012): dublê compartilhado + reproducer"]

        def diff_stat(self, wt):  # noqa: ANN001
            return " tests/helpers/falsos.js | 15 +++"

        def changed_files(self, wt):  # noqa: ANN001
            return ["src/casca.js", "tests/helpers/falsos.js"]

    ctx = make_ctx(factory, script)
    ctx.worktrees = _Trees()
    state = StoryState(story_id="SB-012", title="Boot")
    folder = factory.root / ".loompa" / "specs" / "SB-012"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "plan.md").write_text("# Plano\n")
    (folder / "tasks.md").write_text("- [x] 1. test: reproducer\n- [ ] 2. fix: casca.js\n")
    await ArchitectAgent(ctx).amend(
        state, "os entregáveis do T1 não estão na árvore", source="worker"
    )
    assert "811d8f7" in briefs[-1] and "tests/helpers/falsos.js" in briefs[-1]
    await ctx.aclose()
