"""Prompt-cache layout, Anthropic cache_control and tool-history pruning."""

from __future__ import annotations

import httpx
import respx

from loompa.agents.worker import prune_tool_history
from loompa.config import default_config
from loompa.llm import Message, ToolCall
from loompa.llm.providers import AnthropicProvider


def test_prune_collapses_old_tool_results_only():
    msgs = [Message("system", "s", cache=True), Message("user", "u")]
    for i in range(10):
        msgs.append(Message("assistant", "", tool_calls=[ToolCall(f"c{i}", "read_file", {})]))
        msgs.append(
            Message(
                "tool", f"line one of {i}\n" + "x" * 2000, tool_call_id=f"c{i}", name="read_file"
            )
        )
    pruned = prune_tool_history(msgs, keep_last=3)
    assert pruned == 7
    tools = [m for m in msgs if m.role == "tool"]
    assert all(t.content.startswith("[pruned] earlier read_file result") for t in tools[:7])
    assert all(len(t.content) > 2000 for t in tools[-3:])
    assert "line one of 0" in tools[0].content
    assert prune_tool_history(msgs, keep_last=3) == 0  # idempotent
    short = [Message("tool", "ok", tool_call_id="x", name="done")] * 5
    assert prune_tool_history(short, keep_last=1) == 0  # short outputs untouched


def test_prune_keeps_web_results_the_research_is_for():
    """contas Sprint 2: four searches, then code reads; the pruning dropped the searches and the
    Analyst answered that the results "were not available to read"."""
    web = '<external_data source="tavily/tavily_search">\n' + "r" * 5000 + "\n</external_data>"
    msgs = [Message("system", "s"), Message("user", "u")]
    for i, (name, content) in enumerate(
        [("tavily_search", web)] * 4
        + [("read_file", "f\n" + "x" * 3000)] * 8
        + [("tavily_search", web)] * 2
    ):
        msgs.append(Message("assistant", "", tool_calls=[ToolCall(f"c{i}", name, {})]))
        msgs.append(Message("tool", content, tool_call_id=f"c{i}", name=name))
    prune_tool_history(msgs, keep_last=3)
    tools = [m for m in msgs if m.role == "tool"]
    searches = [t for t in tools if t.name == "tavily_search"]
    assert all(t.content == web for t in searches)  # the 4 older ones fit the web budget
    reads = [t for t in tools if t.name == "read_file"]
    assert all(t.content.startswith("[pruned]") for t in reads[:-1])


@respx.mock
async def test_anthropic_marks_cached_system_block(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    route = respx.post("https://api.anthropic.com/v1/messages").mock(
        return_value=httpx.Response(
            200,
            json={
                "content": [{"type": "text", "text": "hi"}],
                "usage": {"input_tokens": 1, "output_tokens": 1},
            },
        )
    )
    p = AnthropicProvider("anthropic", default_config().providers["anthropic"])
    await p.complete(
        "claude-sonnet-5", [Message("system", "stable", cache=True), Message("user", "u")]
    )
    body = route.calls[0].request.content.decode()
    assert '"cache_control":{"type":"ephemeral"}' in body and '"text":"stable"' in body
    await p.complete("claude-sonnet-5", [Message("system", "plain"), Message("user", "u")])
    assert '"system":"plain"' in route.calls[1].request.content.decode()
    await p.aclose()


async def test_worker_prompt_has_stable_prefix(tmp_path, monkeypatch):
    """Task-specific text lives only in the user message; constitution/spec/plan in the system block."""
    from loompa.agents.worker import WorkerAgent
    from loompa.engine import EngineContext, StoryState
    from loompa.factory import bootstrap_factory
    from loompa.llm import MockProvider, ModelRouter

    monkeypatch.setenv("LOOMPA_HOME", str(tmp_path / "hub"))
    f = bootstrap_factory(tmp_path / "repo", name="P", preset="custom").factory
    seen: list[list[Message]] = []

    def script(model, messages, tools):
        seen.append(list(messages))
        return [ToolCall("d", "done", {"summary": "ok"})]

    provider = MockProvider("m", script=script)
    ctx = EngineContext.build(
        f,
        router=ModelRouter(f.config, providers=dict.fromkeys(f.config.providers, provider)),
        dry_run=True,
    )
    state = StoryState(story_id="S-001", title="Login", allowed_paths=["src/"])
    aci = ctx.aci_for(tmp_path / "repo")
    await WorkerAgent(ctx)._run_task(
        state, aci, 1, "criar tela", "SPEC-TEXT", "PLAN-TEXT", "- [ ] T1: criar tela"
    )
    await WorkerAgent(ctx)._run_task(
        state,
        aci,
        2,
        "criar teste",
        "SPEC-TEXT",
        "PLAN-TEXT",
        "- [x] T1: criar tela\n- [ ] T2: criar teste",
    )
    s1, s2 = seen[0][0], seen[1][0]
    assert (
        s1.role == "system" and s1.cache and s1.content == s2.content
    )  # identical prefix across tasks
    assert (
        "SPEC-TEXT" in s1.content
        and "PLAN-TEXT" in s1.content
        and "Regras invioláveis" in s1.content
    )
    assert "criar tela" in seen[0][1].content and "criar tela" not in s1.content
    ctx.close()


def test_the_budget_counts_written_files_and_old_writes_are_compacted():
    """tamagotchi SF-008 (14/10): the Worker wrote whole files as tool arguments; the budget
    counted only text, never fired, and tasks grew from 15k to 126k tokens."""
    from loompa.agents.toolbox import PRUNED
    from loompa.llm import Message, ToolCall

    big = "x" * 30_000
    msgs = [Message("system", "s"), Message("user", "task")]
    for n in range(5):
        msgs.append(
            Message(
                "assistant",
                "",
                tool_calls=[ToolCall(f"w{n}", "write_file", {"path": f"a{n}.js", "content": big})],
            )
        )
        msgs.append(Message("tool", "written", tool_call_id=f"w{n}", name="write_file"))
    prune_tool_history(msgs, keep_last=2, budget_chars=100_000)
    written = [m.tool_calls[0].arguments["content"] for m in msgs if m.role == "assistant"]
    assert all(w.startswith(PRUNED) for w in written[:3]) and written[3:] == [big, big]
    assert [m.tool_calls[0].arguments["path"] for m in msgs if m.role == "assistant"][0] == "a0.js"
    # under the budget nothing changes: the prompt cache keeps hitting
    small = [Message("assistant", "", tool_calls=[ToolCall("w", "write_file", {"content": big})])]
    prune_tool_history(small, keep_last=0, budget_chars=100_000)
    assert small[0].tool_calls[0].arguments["content"] == big


def test_old_edit_file_texts_are_compacted_too():
    """tamagotchi SF-036 (SP-030): `edit_file` takes `old`/`new`, which the compaction did not
    know; 40-90k-token sprite edits stayed whole and the history grew to 640k tokens."""
    from loompa.agents.toolbox import PRUNED

    big = "x" * 30_000
    msgs = [Message("system", "s"), Message("user", "task")]
    for n in range(4):
        edit = {"path": "sprites.js", "old": big, "new": big}
        msgs.append(Message("assistant", "", tool_calls=[ToolCall(f"e{n}", "edit_file", edit)]))
        msgs.append(Message("tool", "edited", tool_call_id=f"e{n}", name="edit_file"))
    prune_tool_history(msgs, keep_last=1, budget_chars=100_000)
    args = [m.tool_calls[0].arguments for m in msgs if m.role == "assistant"]
    assert all(a["old"].startswith(PRUNED) and a["new"].startswith(PRUNED) for a in args[:3])
    assert args[3]["new"] == big and args[0]["path"] == "sprites.js"


async def test_a_task_out_of_calls_while_writing_goes_on_in_the_same_conversation(tmp_path, monkeypatch):
    """Review of 27/10 (P2): 30 tasks ended at the call limit and each started over, reading
    everything again. Still writing and not looping, it gets the same budget once more there."""
    from loompa.agents.worker import LIMIT_CONTINUE, WorkerAgent
    from loompa.engine import EngineContext, StoryState
    from loompa.factory import bootstrap_factory
    from loompa.llm import MockProvider, ModelRouter

    monkeypatch.setenv("LOOMPA_HOME", str(tmp_path / "hub"))
    f = bootstrap_factory(tmp_path / "repo", name="P", preset="custom").factory
    f.config.schedule.worker_max_iterations = 2
    seen: list[list[Message]] = []
    n = {"i": 0}

    def script(model, messages, tools):
        seen.append(list(messages))
        n["i"] += 1
        if any(LIMIT_CONTINUE.splitlines()[0] in (m.content or "") for m in messages):
            return [ToolCall("d", "done", {"summary": "ok"})]
        return [ToolCall(f"w{n['i']}", "write_file", {"path": f"src/a{n['i']}.py", "content": "x = 1\n"})]

    provider = MockProvider("m", script=script)
    ctx = EngineContext.build(
        f, router=ModelRouter(f.config, providers=dict.fromkeys(f.config.providers, provider)), dry_run=True
    )
    state = StoryState(story_id="S-001", title="Login", allowed_paths=["src/"])
    aci = ctx.aci_for(tmp_path / "repo")
    res = await WorkerAgent(ctx)._run_task(state, aci, 1, "criar tela", "SPEC", "PLAN", "- [ ] T1: criar tela")
    assert res.ok
    after = next(m for m in seen if any(LIMIT_CONTINUE.splitlines()[0] in (x.content or "") for x in m))
    # the same conversation: the first rounds' calls and results are still in it
    assert {"w1", "w2"} <= {m.tool_call_id for m in after if m.role == "tool"}
    assert "worker.continued" in [e["type"] for e in ctx.store.events_since(0, limit=1000)]
    await ctx.aclose()


def test_a_compaction_leaves_room_so_the_next_rounds_keep_the_cache():
    """Cost analysis of November (2.6): the cut stopped just under the budget, the next round
    passed it again and rewrote a message 7 back, and the cache was lost almost every round."""
    from loompa.agents.toolbox import COMPACT_TO, _size

    def read(n: int) -> list[Message]:
        call = ToolCall(f"r{n}", "read_file", {"path": f"f{n}.js"})
        return [
            Message("assistant", "", tool_calls=[call]),
            Message("tool", f"conteúdo {n} " + "y" * 9_000, tool_call_id=f"r{n}", name="read_file"),
        ]

    msgs = [Message("system", "s"), Message("user", "task")]
    for n in range(12):
        msgs += read(n)
    assert prune_tool_history(msgs, keep_last=6, keep_files_chars=25_000, budget_chars=100_000)
    assert sum(_size(m) for m in msgs) <= COMPACT_TO * 100_000
    before = [m.content for m in msgs]
    for n in range(12, 16):  # a few more rounds: the history grows, nothing earlier changes
        msgs += read(n)
        assert prune_tool_history(msgs, keep_last=6, keep_files_chars=25_000, budget_chars=100_000) == 0
    assert [m.content for m in msgs[: len(before)]] == before


def test_a_big_opening_does_not_make_the_history_rewrite_every_round():
    """Tamagotchi SP-041/042 (08/11): a 47k-token opening under a 64k-token budget left the
    half-budget target out of reach, so the result leaving the last two was rewritten nearly
    every round and the plan's cache read nothing back (54% of its allowance). The opening is
    the floor, the budget is growth past it, and a cut holds the next one off until the history
    grew by half the budget again."""
    from loompa.agents.toolbox import next_compaction, opening_size

    def read(n: int) -> list[Message]:
        call = ToolCall(f"r{n}", "read_file", {"path": f"f{n}.js"})
        return [
            Message("assistant", "", tool_calls=[call]),
            Message("tool", f"conteúdo {n} " + "y" * 4_000, tool_call_id=f"r{n}", name="read_file"),
        ]

    budget = 64_000
    msgs = [Message("system", "s" * 47_000), Message("user", "task")]
    floor, compact_at, rewrites = opening_size(msgs), 0, 0
    assert floor == 47_004
    for n in range(40):  # a long task: 40 rounds of reads
        msgs += read(n)
        before = [m.content for m in msgs]
        if prune_tool_history(
            msgs, keep_last=6, keep_files_chars=budget // 4, budget_chars=budget,
            floor_chars=floor, start_at=compact_at,
        ):
            compact_at = next_compaction(msgs, budget)
            rewrites += 1
        else:
            assert [m.content for m in msgs] == before
    assert msgs[0].content == "s" * 47_000  # the opening is never cut
    assert 1 <= rewrites <= 5  # was one per round once past the budget


def test_size_signals_excludes_docs_assets_and_tests():
    """Ancillary files like docs, icons and tests should not inflate the fence count to promote stories to COMPLEX."""
    from loompa.plan_check import size_signals

    tasks = ["T1: change button", "T2: update docs"]
    mixed_files = [
        "src/components/button.tsx",
        "src/components/theme.ts",
        "README.md",
        "docs/architecture.md",
        "docs/guide.txt",
        "assets/logo.svg",
        "public/favicon.ico",
        "tests/test_button.test.ts",
        "tests/fixtures/data.jsonl",
    ]
    # 9 total files, but only 2 substantive code files -> fence count should not exceed MAX_FILES (8)
    assert size_signals(tasks, mixed_files) == []

    # 9 substantive code files -> fence count exceeds 8
    real_code_files = [f"src/module_{i}.py" for i in range(9)]
    signals = size_signals(tasks, real_code_files)
    assert len(signals) == 1
    assert "9 paths in the fence (over 8)" in signals[0]


async def test_router_reasoning_effort_unsupported_fallback():
    """If a provider rejects `reasoning_effort` with HTTP 400, the router retries without it."""
    from loompa.config import default_config
    from loompa.llm import LLMError, MockProvider, ModelRouter

    calls_seen: list[str] = []

    def mock_script(model, messages, tools=None):
        effort = provider.calls[-1]["reasoning_effort"]
        calls_seen.append(effort)
        if effort:
            raise LLMError("unsupported parameter: 'reasoning_effort'", status=400)
        return "ok"

    cfg = default_config()
    provider = MockProvider("mock", script=mock_script)
    router = ModelRouter(cfg, providers=dict.fromkeys(cfg.providers, provider), max_retries=1)

    res = await router.complete("worker", [Message("user", "hi")], reasoning_effort="low")
    assert res.response.text == "ok"
    assert len(calls_seen) == 2
    assert calls_seen[0] == "low"
    assert calls_seen[1] == ""
    # remembered by the router, not written into the shared candidate (08/11)
    assert not any(c.plain_effort for cs in cfg.models.tiers.values() for c in cs)
    await router.complete("worker", [Message("user", "hi")], reasoning_effort="low")
    assert calls_seen[2] == ""  # the next call goes without it at once
    router.reset_providers()  # a new key or settings: worth trying the parameter again
    await router.complete("worker", [Message("user", "hi")], reasoning_effort="low")
    assert calls_seen[3] == "low"


def test_only_a_400_naming_the_effort_parameter_drops_it():
    from loompa.llm import LLMError
    from loompa.llm.router import rejects_effort

    assert rejects_effort(LLMError("unsupported parameter: 'reasoning_effort'", status=400))
    assert rejects_effort(LLMError("reasoning.effort is not supported for this model", status=400))
    assert not rejects_effort(LLMError("reasoning_effort: upstream overloaded", status=503))
    assert not rejects_effort(LLMError("the effort to parse your JSON failed", status=400))


async def test_worker_stable_prompt_invariants_first(tmp_path, monkeypatch):
    """Factory-wide invariants (constitution, grounding, outline) must appear before story spec/plan in stable prompt."""
    from loompa.agents.worker import WorkerAgent
    from loompa.engine.context import EngineContext
    from loompa.engine.state import StoryState
    from loompa.factory import bootstrap_factory
    from loompa.llm import MockProvider, ModelRouter

    monkeypatch.setenv("LOOMPA_HOME", str(tmp_path / "hub"))
    f = bootstrap_factory(tmp_path / "repo", name="P", preset="custom").factory
    system_prompts: list[str] = []

    def script(model, messages, tools=None):
        for m in messages:
            if m.role == "system":
                system_prompts.append(m.content)
        return [ToolCall("1", "done", {})]

    provider = MockProvider("mock", script=script)
    ctx = EngineContext.build(
        f, router=ModelRouter(f.config, providers=dict.fromkeys(f.config.providers, provider)), dry_run=True
    )
    state = StoryState(story_id="S-001", title="Login Feature", allowed_paths=["src/"])
    aci = ctx.aci_for(tmp_path / "repo")
    res = await WorkerAgent(ctx)._run_task(
        state, aci, 1, "task one", "SPEC CONTENT", "PLAN CONTENT", "- [ ] T1: task one", outline="OUTLINE CONTENT"
    )
    assert res.ok
    assert len(system_prompts) > 0
    sys_content = system_prompts[0]
    idx_outline = sys_content.find("## Repository outline")
    idx_story = sys_content.find("## Story S-001")
    idx_spec = sys_content.find("## Spec")
    idx_plan = sys_content.find("## Plan")

    assert idx_outline != -1
    assert idx_story != -1
    assert idx_spec != -1
    assert idx_plan != -1
    # Invariant outline must come BEFORE story, spec and plan
    assert idx_outline < idx_story < idx_spec < idx_plan
    await ctx.aclose()
