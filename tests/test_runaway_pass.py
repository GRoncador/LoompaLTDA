"""A fix pass that cannot converge (app-batucada SF-004, 21/11): one fix pass ran six hours inside
its 40 calls, each MiMo Pro call thinking 50-96k tokens over a criterion no code could meet ("tap
Pause while stopped" against one Play/Pause button), three cut calls went to the same model behind
other upstreams, and three edits missed because `old` was written from memory."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from loompa.aci.tools import ACI, ToolError, closest_passage
from loompa.agents import revision
from loompa.agents.base import AgentResult
from loompa.agents.dryrun import dry_run_script, role_of
from loompa.config import default_config
from loompa.config.schema import ModelCandidate
from loompa.engine import load_state
from loompa.factory import Factory
from loompa.finance import CostTracker
from loompa.llm import Message, MockProvider, ModelRouter
from loompa.llm.providers import LLMResponse
from loompa.store import Store
from loompa.trace import Tracer
from test_engine import factory, make_ctx, seed_story  # noqa: F401

# ---------------------------------------------------------------- a stale `old` gets the passage


def test_a_missed_edit_shows_the_passage_as_it_is_now(tmp_path: Path):
    body = "\n".join(
        ["import x", "", "it('critério 10', () => {", "  const a = montar()", "  a.botao.click()",
         "  expect(a.soou).toBe(false)", "})", "", "it('outro', () => {})"]
    )
    (tmp_path / "t.test.ts").write_text(body + "\n")
    aci = ACI(tmp_path)
    aci.tool_read_file("t.test.ts")
    stale = "it('critério 10', () => {\n  const a = montarPagina()\n  a.botao.click()\n})"
    with pytest.raises(ToolError) as err:
        aci.tool_edit_file("t.test.ts", stale, "x")
    said = str(err.value)
    assert "closest passage" in said and "lines 3-6" in said and "const a = montar()" in said
    with pytest.raises(ToolError) as err:
        aci.tool_edit_file("t.test.ts", "nada disso\nexiste aqui", "x")
    assert "closest passage" not in str(err.value)  # nothing shared: no guess shown


def test_the_closest_passage_is_none_when_no_line_is_shared():
    assert closest_passage("a\nb\nc\n", "x\ny") is None
    assert closest_passage("a\nb\nc\n", "") is None
    assert closest_passage("a\nb\nc\nd\n", "b\nC") == (2, 3, "b\nc")


# ------------------------------------------- a cut at the ceiling goes to another model, not upstream


async def test_a_call_cut_at_the_ceiling_skips_the_same_model_behind_another_provider(tmp_path):
    cfg = default_config()
    cfg.models.tiers = {
        "tier2": [
            ModelCandidate(provider="go", model="mimo-pro"),
            ModelCandidate(provider="or", model="xiaomi/mimo-pro"),
            ModelCandidate(provider="hk", model="haiku"),
        ]
    }
    cfg.models.matrix = {}
    cfg.models.full_output_tokens = cfg.models.light_output_tokens = 900
    cfg.models.max_output_ceiling = 900  # already at the ceiling: no bigger retry
    asked: list[str] = []

    def cut(name: str):
        def script(model: str, *a: Any) -> LLMResponse:
            asked.append(name)
            return LLMResponse("", [], model, name, 100, 900, finish_reason="length")

        return script

    def ok(model: str, *a: Any) -> LLMResponse:
        asked.append("hk")
        return LLMResponse("pronto", [], model, "hk", 100, 20, finish_reason="stop")

    router = ModelRouter(
        cfg,
        tracker=CostTracker(Store(":memory:"), cfg, "f"),
        providers={
            "go": MockProvider("go", script=cut("go")),
            "or": MockProvider("or", script=cut("or")),
            "hk": MockProvider("hk", script=ok),
        },
        tracer=Tracer(tmp_path),
    )
    routed = await router.complete("architect", [Message("user", "go")], story_id="S-1")
    assert routed.response.text == "pronto"
    assert asked == ["go", "hk"]  # the MiMo behind OpenRouter was not asked the same call


async def test_the_same_model_is_still_tried_when_it_is_all_that_is_left(tmp_path):
    cfg = default_config()
    cfg.models.tiers = {
        "tier2": [
            ModelCandidate(provider="go", model="mimo-pro"),
            ModelCandidate(provider="or", model="xiaomi/mimo-pro"),
        ]
    }
    cfg.models.matrix = {}
    cfg.models.full_output_tokens = cfg.models.light_output_tokens = 900
    cfg.models.max_output_ceiling = 900
    answers = iter(
        [
            LLMResponse("", [], "m", "go", 100, 900, finish_reason="length"),
            LLMResponse("pronto", [], "m", "or", 100, 20, finish_reason="stop"),
        ]
    )
    router = ModelRouter(
        cfg,
        tracker=CostTracker(Store(":memory:"), cfg, "f"),
        providers={
            "go": MockProvider("go", script=lambda *a: next(answers)),
            "or": MockProvider("or", script=lambda *a: next(answers)),
        },
        tracer=Tracer(tmp_path),
    )
    routed = await router.complete("architect", [Message("user", "go")], story_id="S-1")
    assert routed.response.text == "pronto"


# ------------------------------------------------ a pass ends on its working time, pauses included


async def test_a_resumed_fix_pass_past_its_time_goes_to_the_inspector_when_green(  # noqa: F811
    factory: Factory, monkeypatch  # noqa: F811
):
    from loompa.agents.worker import FIX_ROUND

    calls = {"n": 0}

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if role_of(messages) == "worker":
            calls["n"] += 1
            if calls["n"] == 2:
                from loompa.llm import EnginePaused

                raise EnginePaused("worker")
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "Tela de boas-vindas")
    worker, state, wt = await _pause_fix(ctx, sid, work_ms=91 * 60_000, green=True)
    before = calls["n"]
    result = await worker._fix_pass(state, wt)
    assert calls["n"] == before  # no call: its 90 minutes were spent before the pause
    assert result.ok and not result.blocked_reason
    assert _events(ctx, "worker.fix_capped") and _events(ctx, "agent.work_capped")
    assert not revision.path_for(ctx.root, sid, FIX_ROUND).exists()  # the next fix starts fresh
    await ctx.aclose()


async def test_a_pass_past_its_time_with_red_tests_goes_to_the_inspector_too(
    factory: Factory, monkeypatch  # noqa: F811
):
    calls = {"n": 0}

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if role_of(messages) == "worker":
            calls["n"] += 1
            if calls["n"] == 2:
                from loompa.llm import EnginePaused

                raise EnginePaused("worker")
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "Tela de boas-vindas")
    worker, state, wt = await _pause_fix(ctx, sid, work_ms=91 * 60_000, green=False)
    result = await worker._fix_pass(state, wt)
    assert result.ok and _events(ctx, "worker.fix_capped")[0]["green"] is False
    await ctx.aclose()


def test_a_main_pass_past_its_time_says_so():
    from loompa.agents import worker

    src = __import__("inspect").getsource(worker.WorkerAgent._run_task)
    assert "minutes, the time a pass may take" in src and "work_cap_ms=work_cap_ms" in src


async def test_a_round_saved_without_its_time_is_measured_from_the_events(  # noqa: F811
    factory: Factory,  # noqa: F811
):
    from loompa.agents.worker import WorkerAgent

    ctx = make_ctx(factory)
    sid = seed_story(ctx, "Tela de boas-vindas")
    emit = ctx.emit
    emit("worker.task_finished", story_id=sid, task=0, outcome="finished")  # the earlier fix
    emit("llm.call", story_id=sid, role="worker", duration_ms=999_000)  # not this pass's
    emit("worker.task_started", story_id=sid, task=0)
    emit("llm.call", story_id=sid, role="worker", duration_ms=40 * 60_000)
    emit("llm.call", story_id=sid, role="inspector", duration_ms=5 * 60_000)
    emit("worker.task_finished", story_id=sid, task=0, outcome="paused")
    emit("worker.task_started", story_id=sid, task=0)
    emit("llm.call", story_id=sid, role="worker", duration_ms=30 * 60_000)
    assert WorkerAgent(ctx)._paused_work_ms(sid, 0) == 70 * 60_000
    await ctx.aclose()


async def _pause_fix(ctx, sid, *, work_ms: int | None, green: bool):  # noqa: ANN001
    from loompa.agents.worker import PAUSED_KEY, WorkerAgent
    from loompa.llm import EnginePaused

    state = load_state(ctx, sid)
    wt = ctx.worktrees.create(sid, title=state.title)
    state.failure_history = ['[findings]\n- UX-1 (medium): o texto some [in a.js] quoting: "x"']
    worker = WorkerAgent(ctx)
    with pytest.raises(EnginePaused):
        await worker._fix_pass(state, wt)
    path = revision.path_for(ctx.root, sid, PAUSED_KEY.format(number=0))
    kept = json.loads(path.read_text())
    assert isinstance(kept.get("work_ms", 0), int)
    if work_ms is None:
        kept.pop("work_ms", None)
    else:
        kept["work_ms"] = work_ms
    kept.setdefault("guard", {})["green"] = int(green)
    path.write_text(json.dumps(kept))
    return worker, state, wt


def _events(ctx, kind: str) -> list[dict]:  # noqa: ANN001
    rows = ctx.store._q("SELECT payload_json FROM events WHERE type = ?", (kind,))
    return [json.loads(r["payload_json"] or "{}") for r in rows]


# ------------------------------------------ an unmeetable criterion reaches the PO on the first FAIL


async def test_an_unmeetable_criterion_goes_to_the_product_owner_at_the_first_failure(  # noqa: F811
    factory: Factory, monkeypatch  # noqa: F811
):
    from loompa.engine import graph
    from loompa.engine.graph import node_test

    ctx = make_ctx(factory)
    sid = seed_story(ctx, "Tocar e pausar")
    state = load_state(ctx, sid)
    state.acceptance = ["o botão mostra Tocar quando parado", "parado, tocar em Pausar não soa"]
    state.route = ["intake", "spec", "plan", "dev", "test", "review"]
    failed = [
        {"text": "parado, tocar em Pausar não soa", "reason": "o botão mostra Tocar parado",
         "unmeetable": True}
    ]

    async def review(self, st, wt):  # noqa: ANN001
        return AgentResult(
            ok=False, summary="[acceptance] FAIL",
            data={"verdict": "FAIL", "failed_criteria": failed},
        )

    seen: list[tuple[list, bool]] = []

    async def judged(self, st, crit, *, first=False):  # noqa: ANN001
        seen.append((crit, first))
        return AgentResult(ok=True, summary="The Product Owner rewrote criterion 2")

    monkeypatch.setattr(graph.InspectorAgent, "run", review)
    monkeypatch.setattr(graph.DeployerAgent, "as_it_lands", lambda self, st, wt: None)
    monkeypatch.setattr(graph.ProductOwnerAgent, "review_judged_criteria", judged)
    after = await node_test(ctx, state)
    assert seen == [(failed, True)]
    assert after.phase == "dev" and after.failure_history[-1].startswith("The Product Owner")
    await ctx.aclose()


def test_the_judge_and_the_product_owner_know_an_unmeetable_criterion():
    from loompa.agents.inspector import JUDGE_SYSTEM
    from loompa.agents.product_owner import JUDGED_SYSTEM

    assert '"unmeetable": bool' in JUDGE_SYSTEM and "When unsure, false" in JUDGE_SYSTEM
    assert "the screens the founder approved rule out" in JUDGED_SYSTEM


def test_ignoring_generated_folders_is_not_a_finding():
    """SF-004 (21/11): the Inspector held a `.gitignore` line for `dist/` as a high finding."""
    from loompa.agents.inspector import JUDGE_SYSTEM

    assert "repository hygiene, not a finding" in JUDGE_SYSTEM


async def test_a_pass_stopped_for_checking_after_green_tests_is_a_finished_one(  # noqa: F811
    factory: Factory, monkeypatch  # noqa: F811
):
    """SF-004 (21/11): the fix was done and green, the guard stopped the pass after six more
    checks, and the story climbed the ladder into a second fix pass on finished work."""
    from loompa.agents.base import LoopResult
    from loompa.agents.loopguard import GREEN_STOP_AT
    from loompa.agents.worker import WorkerAgent

    ctx = make_ctx(factory)
    sid = seed_story(ctx, "Tela de boas-vindas")
    state = load_state(ctx, sid)
    wt = ctx.worktrees.create(sid, title=state.title)
    state.failure_history = ['[findings]\n- UX-1 (medium): o texto some [in a.js] quoting: "x"']

    async def checking(self, messages, toolbox, **kw):  # noqa: ANN001
        guard = kw["guard"]
        guard.green, guard.unchanged = True, GREEN_STOP_AT
        return LoopResult("loop", "", tool_calls=7)

    monkeypatch.setattr(WorkerAgent, "tool_loop", checking)
    result = await WorkerAgent(ctx)._fix_pass(state, wt)
    assert result.ok and _events(ctx, "worker.green_stop")
    await ctx.aclose()
