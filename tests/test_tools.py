"""Fase 4 (ADR-0009): permission profiles per role, protected files and the generic tool loop."""

from __future__ import annotations

import json
from typing import Any

import pytest

from loompa.aci.tools import is_protected
from loompa.agents.base import FINAL_JSON, LoompaAgent
from loompa.agents.toolbox import (
    PROFILES,
    READ_TOOLS,
    Toolbox,
    profile_for,
)
from loompa.engine import StoryState
from loompa.factory import Factory
from loompa.llm import Message, ToolCall
from test_engine import factory, make_ctx  # noqa: F401


class Prober(LoompaAgent):
    role = "architect"
    display = "Prober"


# ------------------------------------------------------------------------- profiles


def test_profiles_by_role():
    worker, inspector = profile_for("worker"), profile_for("inspector")
    assert {"write_file", "run_tests", "done", "blocked"} <= worker.tools
    assert worker.write_paths is None  # the story's own plan decides where it may write
    assert "branch_diff" in worker.tools and "branch_diff" not in inspector.tools
    assert "restore_file" in worker.tools and "restore_file" not in inspector.tools
    assert "run_tests" in inspector.tools and not {"write_file", "edit_file"} & inspector.tools
    for role in ("architect", "product", "product_owner", "analyst", "master"):
        p = profile_for(role)
        assert p.tools >= READ_TOOLS and "run_tests" not in p.tools and "done" not in p.tools
        assert p.write_paths == (".loompa/specs/",) and p.worktree_write_paths == ("docs/",)
    unknown = profile_for("deployer")  # anyone else: read only, no writes at all
    assert unknown.tools == READ_TOOLS and unknown.write_paths == ()
    assert set(PROFILES) >= {"worker", "inspector", "analyst"}


async def test_profile_is_enforced_when_the_tool_is_called(factory: Factory):
    ctx = make_ctx(factory)
    box = Toolbox.for_role(ctx, "analyst")
    # the profile, plus reading the whole of a cut text (every role, 09/11)
    assert {t["name"] for t in box.spec()} == set(profile_for("analyst").tools) | {"read_document"}
    # a tool outside the profile is refused even though the model "made it up"
    res = await box.call("run_tests", {})
    assert not res.ok and "not available to the analyst role" in res.output
    # reads work anywhere in the repository
    assert (await box.call("read_file", {"path": "app/calc.py"})).ok
    # a folder is said to be one: "no such file" read as a lost file and woke Wonka (SP-035)
    folder = await box.call("read_file", {"path": "app"})
    assert not folder.ok and "is a folder" in folder.output and "no such file" not in folder.output
    # writes only land in the story artifacts
    outside = await box.call("write_file", {"path": "app/calc.py", "content": "x = 1\n"})
    assert not outside.ok and "outside the plan's paths" in outside.output
    assert (factory.root / "app" / "calc.py").read_text().startswith("def add")
    inside = await box.call(
        "write_file", {"path": ".loompa/specs/S-009/notes.md", "content": "# notas\n"}
    )
    assert inside.ok and (factory.root / ".loompa/specs/S-009/notes.md").is_file()
    await ctx.aclose()


async def test_offered_narrows_the_profile_and_never_widens_it(factory: Factory):
    ctx = make_ctx(factory)
    reader = Toolbox.for_role(ctx, "analyst", offered=READ_TOOLS)
    assert {t["name"] for t in reader.spec()} == set(READ_TOOLS) | {"read_document"}
    refused = await reader.call("write_file", {"path": ".loompa/specs/S-009/x.md", "content": "x"})
    assert not refused.ok and "not available" in refused.output
    wide = Toolbox.for_role(ctx, "analyst", offered=READ_TOOLS | {"run_tests", "done"})
    assert "run_tests" not in {t["name"] for t in wide.spec()}  # the profile is the ceiling
    await ctx.aclose()


async def test_docs_are_writable_only_inside_a_worktree(factory: Factory):
    ctx = make_ctx(factory)
    main_checkout = Toolbox.for_role(ctx, "architect")
    res = await main_checkout.call("write_file", {"path": "docs/adr.md", "content": "# adr\n"})
    assert not res.ok and not (factory.root / "docs").exists()  # never dirty the founder's tree
    in_wt = Toolbox.for_role(ctx, "architect", in_worktree=True)
    assert (await in_wt.call("write_file", {"path": "docs/adr.md", "content": "# adr\n"})).ok
    await ctx.aclose()


async def test_worker_writes_follow_the_plan(factory: Factory):
    ctx = make_ctx(factory)
    box = Toolbox.for_role(ctx, "worker", allowed_paths=["app/"])
    assert (await box.call("write_file", {"path": "app/new.py", "content": "y = 2\n"})).ok
    assert not (await box.call("write_file", {"path": "other.py", "content": "y"})).ok
    assert (await box.call("note_learning", {"title": "dívida"})).ok and box.learnings
    await ctx.aclose()


# --------------------------------------------------------------------- protected files


def test_is_protected():
    for rel in (
        ".env",
        "app/.env.production",
        ".loompa/.env",
        ".loompa/state.db",
        ".loompa/logs/S-001.log",
        ".git/config",
        "certs/server.pem",
        "secrets.env",
        "config/prod.env",
        "id_rsa",
    ):
        assert is_protected(rel), rel
    for rel in (".env.example", "app/calc.py", ".loompa/specs/S-001/spec.md", "docs/env.md", "."):
        assert not is_protected(rel), rel


@pytest.mark.parametrize("role", ["worker", "analyst", "inspector"])
async def test_no_role_can_read_or_write_credentials(factory: Factory, role: str):
    (factory.root / ".env").write_text("STRIPE_KEY=sk-live-do-not-leak\n")
    (factory.root / ".loompa" / ".env").write_text("TAVILY_API_KEY=tvly-do-not-leak\n")
    (factory.root / ".env.example").write_text("STRIPE_KEY=\n")
    ctx = make_ctx(factory)
    box = Toolbox.for_role(ctx, role, allowed_paths=[""] if role == "worker" else None)
    for path in (".env", ".loompa/.env", ".loompa/state.db", ".git/config"):
        res = await box.call("read_file", {"path": path})
        assert not res.ok and "protected file" in res.output, path
        assert "do-not-leak" not in res.output
    assert (await box.call("read_file", {"path": ".env.example"})).ok
    if role == "worker":
        res = await box.call("write_file", {"path": ".env", "content": "X=1\n"})
        assert not res.ok and "protected file" in res.output
    await ctx.aclose()


# ---------------------------------------------------------------------------- the loop


def scripted_loop(replies: list[Any]):
    """A provider script that answers with `replies` in order (a repeat of the last one after)."""
    seen: list[list[Message]] = []

    def script(model: str, messages: list[Message], tools: list[dict[str, Any]] | None) -> Any:
        seen.append(list(messages))
        return replies[min(len(seen) - 1, len(replies) - 1)]

    return script, seen


async def test_loop_runs_tools_and_ends_on_plain_text(factory: Factory):
    script, seen = scripted_loop(
        [[ToolCall("c1", "list_dir", {"path": "app"})], "terminei: só há calc.py"]
    )
    ctx = make_ctx(factory, script)
    agent = Prober(ctx)
    box = agent.explore_tools()
    messages = [Message("system", "s"), Message("user", "u")]
    res = await agent.tool_loop(messages, box, story=StoryState(story_id="S-1", title="t"))
    assert res.ended_by == "text" and res.text.startswith("terminei") and res.tool_calls == 1
    tool_msgs = [m for m in messages if m.role == "tool"]
    assert len(tool_msgs) == 1 and "calc.py" in tool_msgs[0].content
    events = [e for e in ctx.store.events_since(0, limit=1000) if e["type"] == "tool.call"]
    assert events[0]["payload"]["tool"] == "list_dir" and events[0]["payload"]["ok"] is True
    assert seen[0] and len(seen) == 2
    await ctx.aclose()


async def test_loop_stops_at_terminal_tools_without_running_them(factory: Factory):
    script, _ = scripted_loop(
        [
            [
                ToolCall("c1", "read_file", {"path": "app/calc.py"}),
                ToolCall("c2", "done", {"summary": "ok"}),
            ]
        ]
    )
    ctx = make_ctx(factory, script)
    agent = Prober(ctx)
    box = Toolbox.for_role(ctx, "worker")
    res = await agent.tool_loop(
        [Message("system", "s"), Message("user", "u")], box, terminal=("done", "blocked")
    )
    assert res.ended_by == "done" and res.args == {"summary": "ok"} and res.tool_calls == 1
    await ctx.aclose()


async def test_loop_nudges_once_and_reports_the_limit(factory: Factory):
    script, seen = scripted_loop(["ainda pensando", [ToolCall("c", "list_dir", {})]])
    ctx = make_ctx(factory, script)
    agent = Prober(ctx)
    messages = [Message("system", "s"), Message("user", "u")]
    res = await agent.tool_loop(
        messages, agent.explore_tools(), max_iterations=3, nudge="continue com as ferramentas"
    )
    assert res.ended_by == "limit" and res.tool_calls == 2
    assert any(m.role == "user" and m.content == "continue com as ferramentas" for m in messages)
    await ctx.aclose()


@pytest.mark.parametrize("budget, pruned", [(200_000, False), (1_000, True)])
async def test_loop_prunes_old_tool_results_only_past_the_budget(
    factory: Factory, budget: int, pruned: bool
):
    # four files: rounds paging one file in a row would not spend the budget (SP-025, 87)
    for i in (1, 2, 3, 4):
        (factory.root / "app" / f"big{i}.py").write_text(
            "\n".join(f"x{n} = {n}" for n in range(150))
        )
    script, _ = scripted_loop(
        [
            [ToolCall(f"c{i}", "read_file", {"path": f"app/big{i}.py", "lines": 140})]
            for i in (1, 2, 3, 4)
        ]
    )
    ctx = make_ctx(factory, script)
    ctx.config.schedule.context_compact_chars = budget
    agent = Prober(ctx)
    messages = [Message("system", "s"), Message("user", "u")]
    await agent.tool_loop(messages, agent.explore_tools(), max_iterations=4, keep_tool_results=1)
    tools = [m for m in messages if m.role == "tool"]
    assert tools[-1].content.startswith("app/big4.py [")
    assert all(t.content.startswith("[pruned]") == pruned for t in tools[:-1])
    await ctx.aclose()


# ------------------------------------------------------------------ JSON with tools


async def test_ask_json_with_tools_explores_then_answers(factory: Factory):
    script, seen = scripted_loop(
        [
            [ToolCall("c1", "search", {"pattern": "def add"})],
            'Aqui está:\n```json\n{"files": ["app/calc.py"], "tasks": ["x"]}\n```',
        ]
    )
    ctx = make_ctx(factory, script)
    agent = Prober(ctx)
    data = await agent.ask_json_with_tools("sys", "user", agent.explore_tools())
    assert data == {"files": ["app/calc.py"], "tasks": ["x"]}
    assert any(m.role == "tool" and "calc.py" in m.content for m in seen[1])
    await ctx.aclose()


async def test_ask_json_with_tools_is_one_shot_when_disabled(factory: Factory):
    calls: list[tuple[bool, Any]] = []

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        calls.append((True, tools))
        return json.dumps({"ok": True})

    ctx = make_ctx(factory, script)
    ctx.config.schedule.agent_tool_iterations = 0
    agent = Prober(ctx)
    assert await agent.ask_json_with_tools("s", "u", agent.explore_tools()) == {"ok": True}
    assert calls == [(True, None)]  # the plain ask_json path: no tools offered
    await ctx.aclose()


async def test_ask_json_with_tools_forces_an_answer_when_the_budget_runs_out(factory: Factory):
    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if any(m.content == FINAL_JSON for m in messages if m.role == "user"):
            return json.dumps({"approach": "com o que deu"})
        return [ToolCall(f"c{len(messages)}", "list_dir", {})]

    ctx = make_ctx(factory, script)
    agent = Prober(ctx)
    data = await agent.ask_json_with_tools("s", "u", agent.explore_tools(), max_iterations=2)
    assert data == {"approach": "com o que deu"}
    await ctx.aclose()


async def test_ask_json_with_tools_retries_invalid_json_once(factory: Factory):
    script, _ = scripted_loop(["isto não é json", json.dumps({"ok": 1})])
    ctx = make_ctx(factory, script)
    agent = Prober(ctx)
    assert await agent.ask_json_with_tools("s", "u", agent.explore_tools()) == {"ok": 1}
    await ctx.aclose()


async def test_search_never_shows_lines_from_protected_files(factory: Factory):
    (factory.root / "prod.env").write_text("PAYMENT_TOKEN=do-not-leak-from-search\n")
    (factory.root / "app" / "settings.py").write_text("PAYMENT_TOKEN_NAME = 'PAYMENT_TOKEN'\n")
    ctx = make_ctx(factory)
    box = Toolbox.for_role(ctx, "analyst")
    res = await box.call("search", {"pattern": "PAYMENT_TOKEN"})
    assert res.ok and "settings.py" in res.output
    assert "do-not-leak-from-search" not in res.output and "prod.env" not in res.output
    await ctx.aclose()


async def test_the_worker_can_delete_a_file_inside_its_plan_only(factory: Factory):
    """`contas` S-005: asked to remove a leftover `debug.txt`, the Worker had no way to delete
    a file and emptied it instead, so the file stayed in the delivery."""
    ctx = make_ctx(factory)
    (factory.root / "app" / "debug.txt").write_text("resíduo\n")
    box = Toolbox.for_role(ctx, "worker", allowed_paths=["app/"])
    assert "delete_file" in {t["name"] for t in box.spec()}
    res = await box.call("delete_file", {"path": "app/debug.txt"})
    assert res.ok and not (factory.root / "app" / "debug.txt").exists()
    assert not (await box.call("delete_file", {"path": "README.md"})).ok  # outside the plan
    assert (factory.root / "README.md").exists()
    assert not (await box.call("delete_file", {"path": "app"})).ok  # never a folder
    assert not (await box.call("delete_file", {"path": "app/nada.py"})).ok
    reader = Toolbox.for_role(ctx, "inspector")
    assert not (await reader.call("delete_file", {"path": "app/calc.py"})).ok
    await ctx.aclose()


async def test_a_tool_call_without_a_name_never_reaches_the_history(factory: Factory):  # noqa: F811
    """12.1, tamagotchi S-061: a nameless call in the history made every provider answer 400
    ("tool_calls[1] is missing a function name"), and the plan amendment failed on all models."""
    script, seen = scripted_loop(
        [
            [ToolCall("c1", "list_dir", {"path": "app"}), ToolCall("c2", "", {})],
            [ToolCall("c3", "", {})],
            "terminei",
        ]
    )
    ctx = make_ctx(factory, script)
    agent = Prober(ctx)
    messages = [Message("system", "s"), Message("user", "u")]
    res = await agent.tool_loop(
        messages, agent.explore_tools(), story=StoryState(story_id="S-1", title="t")
    )
    assert res.ended_by == "text" and res.tool_calls == 1
    sent = [tc.name for m in seen[-1] for tc in m.tool_calls]
    assert sent == ["list_dir"]  # the nameless ones were never sent back
    assert "had no tool name" in seen[-1][-1].content
    await ctx.aclose()


async def test_an_answer_runs_each_distinct_tool_call_once_and_at_most_the_cap(  # noqa: F811
    factory: Factory,
):
    """ADR-0036 §2, tamagotchi 08/10: one Architect answer asked for 5,331 `find_symbol` calls,
    96% repeats, and every one of them ran and went into the next request."""
    from loompa.agents.base import MAX_CALLS_PER_ANSWER

    answer = [ToolCall(f"r{i}", "read_file", {"path": f"app/f{i}.py"}) for i in range(25)]
    answer += [ToolCall(f"l{i}", "list_dir", {"path": "app"}) for i in range(9)]
    script, seen = scripted_loop([answer, "terminei"])
    ctx = make_ctx(factory, script)
    agent = Prober(ctx)
    messages = [Message("system", "s"), Message("user", "u")]
    res = await agent.tool_loop(
        messages, agent.explore_tools(), story=StoryState(story_id="S-1", title="t")
    )
    assert res.ended_by == "text" and res.tool_calls == MAX_CALLS_PER_ANSWER
    sent = [tc.name for m in seen[-1] for tc in m.tool_calls]
    assert len(sent) == MAX_CALLS_PER_ANSWER
    assert "asked for 34 tool calls, 8 of them repeated" in seen[-1][-1].content
    (ev,) = ctx.store.story_events("S-1", ("tool.trimmed",))
    assert ev["payload"]["asked"] == 34 and ev["payload"]["ran"] == MAX_CALLS_PER_ANSWER
    await ctx.aclose()


async def test_a_call_past_three_times_the_compaction_budget_cuts_the_history_hard(factory: Factory):
    """Fase 21.1: SF-036 grew from 126k to 640k tokens a call while the compaction let it."""
    from loompa.llm import LLMResponse

    big = LLMResponse(content="", tool_calls=[ToolCall("c1", "list_dir", {"path": "app"})],
                      model="m", provider="mock", input_tokens=500_000, output_tokens=10)
    script, seen = scripted_loop([big, "pronto"])
    ctx = make_ctx(factory, script)
    agent = Prober(ctx)
    # the history past the opening is what grew: 1.5M characters of a file read, 500k tokens
    read = ToolCall("r0", "read_file", {"path": "app/big.js"})
    messages = [Message("system", "s"), Message("user", "u"),
                Message("assistant", "", tool_calls=[read]),
                Message("tool", "x" * 1_500_000, tool_call_id="r0", name="read_file"),
                *(m for i in (1, 2) for m in (
                    Message("assistant", "", tool_calls=[ToolCall(f"l{i}", "list_dir", {"path": "app"})]),
                    Message("tool", "big.js", tool_call_id=f"l{i}", name="list_dir")))]
    await agent.tool_loop(messages, agent.explore_tools(), story=StoryState(story_id="S-1", title="t"))
    capped = [e for e in ctx.store.events_since(0, limit=1000) if e["type"] == "llm.context_capped"]
    assert capped and capped[0]["payload"]["tokens"] == 500_000 and capped[0]["payload"]["pruned"]
    assert capped[0]["payload"]["heaviest"][0]["path"] == "app/big.js"
    assert sum(len(m.content) for m in messages) < 100_000  # the read was cut
    # the founder hears it once a story, in plain words
    (note,) = [m for m in ctx.store.list_messages(ctx.slug) if m.story_id == "S-1"]
    assert "500 mil tokens" in note.context and not note.executive_audit()
    await ctx.aclose()


async def test_a_hidden_context_billed_by_the_upstream_neither_shrinks_the_budget_nor_caps(
    factory: Factory,
):
    """SP-043 (SF-065, MiMo Flash through OpenCode): the upstream kept the model's thinking
    between turns and billed it as input, 3.1 characters a token at the first call and 0.4 later
    for the same history. The loop took the ratio call by call, cut a history that fit its budget
    and the hard cap fired on tokens no cut can remove, losing the prompt cache each time."""
    from loompa.llm import LLMResponse

    def turn(i: int, tokens: int) -> LLMResponse:
        return LLMResponse(content="", tool_calls=[ToolCall(f"c{i}", "list_dir", {"path": "app"})],
                           model="m", provider="mock", input_tokens=tokens, output_tokens=10)

    # 9k characters sent: 3k tokens on the first call, then the upstream's own context grows
    script, _ = scripted_loop([turn(1, 3_000), turn(2, 40_000), turn(3, 90_000), "pronto"])
    ctx = make_ctx(factory, script)
    ctx.config.schedule.context_compact_chars = 0
    ctx.config.schedule.context_compact_tokens = 4_000
    agent = Prober(ctx)
    messages = [Message("system", "s" * 8_000), Message("user", "u" * 1_000)]
    await agent.tool_loop(messages, agent.explore_tools(), story=StoryState(story_id="S-1", title="t"))
    kinds = {e["type"] for e in ctx.store.events_since(0, limit=1000)}
    assert "llm.context_capped" not in kinds and "llm.history_compacted" not in kinds
    assert not ctx.store.list_messages(ctx.slug)  # nothing for the founder either
    await ctx.aclose()


def test_releasing_reasoning_renames_older_tool_turns_in_pairs_and_only_once():
    """SP-044 (09/11): MiMo's servers keep each answer's reasoning under its tool call's id and
    put it back on every later call; a new id makes them forget it."""
    from loompa.agents.toolbox import RELEASED, release_reasoning

    messages = [Message("system", "s"), Message("user", "u")]
    for i in range(4):
        messages += [Message("assistant", "", tool_calls=[ToolCall(f"c{i}", "list_dir", {"path": "app"})]),
                     Message("tool", "x", tool_call_id=f"c{i}", name="list_dir")]
    assert release_reasoning(messages, keep_last=2) == 2
    ids = [c.id for m in messages for c in m.tool_calls]
    assert ids == [f"c0{RELEASED}", f"c1{RELEASED}", "c2", "c3"]
    results = [m.tool_call_id for m in messages if m.role == "tool"]
    assert results == ids  # each result still answers its call
    assert release_reasoning(messages, keep_last=2) == 0  # nothing new to let go


async def test_near_the_models_window_the_provider_forgets_the_older_reasoning(
    factory: Factory, monkeypatch: pytest.MonkeyPatch
):
    """A guard, not a saving (Gustavo, 09/11): far from the window nothing changes, so the cache
    holds; past 80% of it the older turns get new ids and the factory's own text stays whole."""
    from loompa.agents import base
    from loompa.agents.toolbox import RELEASED
    from loompa.llm import LLMResponse

    monkeypatch.setattr(base, "context_window", lambda *a: 100_000)

    def turn(i: int, tokens: int) -> LLMResponse:
        return LLMResponse(content="", tool_calls=[ToolCall(f"c{i}", "list_dir", {"path": "app"})],
                           model="m", provider="mock", input_tokens=tokens, output_tokens=10)

    script, _ = scripted_loop([turn(1, 10_000), turn(2, 40_000), turn(3, 70_000), turn(4, 85_000), "pronto"])
    ctx = make_ctx(factory, script)
    agent = Prober(ctx)
    messages = [Message("system", "s"), Message("user", "u")]
    await agent.tool_loop(messages, agent.explore_tools(), story=StoryState(story_id="S-1", title="t"))
    events = ctx.store.events_since(0, limit=1000)
    (ev,) = [e["payload"] for e in events if e["type"] == "llm.reasoning_released"]
    # checked when the 85k answer came: its own turn joins the history after, with its reasoning
    assert ev["tokens"] == 85_000 and ev["window"] == 100_000 and ev["released"] == 1
    ids = [c.id for m in messages for c in m.tool_calls]
    assert ids == [f"c1{RELEASED}", "c2", "c3", "c4"]
    assert not [e for e in events if e["type"] in ("llm.history_compacted", "llm.context_capped")]
    await ctx.aclose()


async def test_an_overflow_lets_the_provider_forget_the_older_reasoning_before_the_retry(
    factory: Factory,
):
    """Compacting the factory's own text alone left the provider's copy of the reasoning, and the
    same call would overflow again."""
    from loompa.agents.toolbox import RELEASED
    from loompa.llm.providers import ContextOverflow

    calls = 0

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise ContextOverflow("context_length_exceeded")
        return "pronto"

    ctx = make_ctx(factory, script)
    agent = Prober(ctx)
    messages = [Message("system", "s"), Message("user", "u")]
    for i in range(3):
        messages += [Message("assistant", "", tool_calls=[ToolCall(f"c{i}", "list_dir", {"path": "app"})]),
                     Message("tool", "x", tool_call_id=f"c{i}", name="list_dir")]
    res = await agent.tool_loop(messages, agent.explore_tools(), story=StoryState(story_id="S-1", title="t"))
    assert res.ended_by == "text" and calls == 2
    assert [c.id for m in messages for c in m.tool_calls][0] == f"c0{RELEASED}"
    (ev,) = [e["payload"] for e in ctx.store.events_since(0, limit=1000) if e["type"] == "llm.history_compacted"]
    assert ev["reason"] == "overflow" and ev["released"] == 1
    await ctx.aclose()


def test_the_hard_cap_counts_the_budget_the_compaction_applies():
    """Wonka (SP-037, 02/11): the cap was three times the token budget while the compaction kept
    the smaller of its characters and tokens budgets; at MiMo's ~3.9 characters a token the
    characters one is the smaller (200k / 3.9 = 51k tokens, not 64k)."""
    from types import SimpleNamespace

    from loompa.agents.base import compaction_chars, compaction_tokens

    sched = SimpleNamespace(context_compact_chars=200_000, context_compact_tokens=64_000)
    assert compaction_chars(sched, 3.9) == 200_000 and compaction_tokens(sched, 3.9) == 51_282
    assert compaction_tokens(sched, 2.5) == 64_000  # the tokens budget is the smaller one
    assert compaction_chars(SimpleNamespace(context_compact_chars=0, context_compact_tokens=0), 3) == 0


async def test_each_round_records_what_it_sent_against_the_budget_it_was_held_to(factory: Factory):
    """The factory's context alarm compares what the loop sent with the budget the compaction
    applied, both from the round (Wonka, SP-048): the provider's own copy of the reasoning, billed
    as input, made 27 of 33 alarms in tamagotchi SP-044..048 while the loop sent under its budget."""
    from loompa.agents.base import compaction_tokens
    from loompa.llm import LLMResponse
    from loompa.trace import read_trace

    def turn(i: int, tokens: int) -> LLMResponse:
        return LLMResponse(content="", tool_calls=[ToolCall(f"c{i}", "list_dir", {"path": "app"})],
                           model="m", provider="mock", input_tokens=tokens, output_tokens=10)

    script, _ = scripted_loop([turn(1, 2_000), turn(2, 9_000), "ok"])
    ctx = make_ctx(factory, script)
    agent = Prober(ctx)
    messages = [Message("system", "s" * 5_000), Message("user", "u")]
    await agent.tool_loop(messages, agent.explore_tools(), story=StoryState(story_id="S-1", title="t"))
    rounds = [
        s for s in read_trace(factory.paths.traces / "S-1.jsonl").spans if s["kind"] == "round"
    ]
    first, second = rounds[0]["attrs"], rounds[1]["attrs"]
    # at the first call's ~2.5 characters a token, the best ratio after it too
    assert abs(first["budget_tokens"] - compaction_tokens(ctx.config.schedule, 2.5)) <= 1
    assert second["budget_tokens"] == first["budget_tokens"]
    # what the provider added beyond what was sent is apart: it is no part of the budget
    assert second["sent_tokens"] < 9_000 and second["provider_tokens"] > 0
    await ctx.aclose()


async def test_a_context_that_grows_three_times_from_its_start_is_traced_once(factory: Factory):
    """Fase 21.1: the trace says which tool and file made a task's context grow, long before
    the cap; SF-036's grew for a day before the cost cap stopped it near US$ 8."""
    from loompa.agents.toolbox import heaviest
    from loompa.llm import LLMResponse

    def turn(i: int, tokens: int) -> LLMResponse:
        return LLMResponse(content="", tool_calls=[ToolCall(f"c{i}", "list_dir", {"path": "app"})],
                           model="m", provider="mock", input_tokens=tokens, output_tokens=10)

    script, _ = scripted_loop([turn(1, 20_000), turn(2, 40_000), turn(3, 70_000), turn(4, 90_000), "ok"])
    ctx = make_ctx(factory, script)
    agent = Prober(ctx)
    messages = [Message("system", "s"), Message("user", "u")]
    await agent.tool_loop(messages, agent.explore_tools(), story=StoryState(story_id="S-1", title="t"))
    grew = ctx.store.story_events("S-1", ("llm.context_grew",))
    assert len(grew) == 1 and grew[0]["payload"]["tokens"] == 70_000
    assert grew[0]["payload"]["first"] == 20_000
    assert not ctx.store.list_messages(ctx.slug)  # below the cap the founder is not bothered
    await ctx.aclose()

    written = [
        Message("assistant", "", tool_calls=[ToolCall("w", "write_file", {"path": "a.js", "content": "x" * 900})]),
        Message("tool", "ok", tool_call_id="w"),
        Message("assistant", "", tool_calls=[ToolCall("r", "read_file", {"path": "b.js"})]),
        Message("tool", "y" * 300, tool_call_id="r"),
    ]
    top = heaviest(written, n=2)
    assert [(t["tool"], t["path"]) for t in top] == [("write_file", "a.js"), ("read_file", "b.js")]
