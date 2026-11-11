"""Fase 1 (ADR-0006): pipeline as data, spec review, graded QA gate, DoD, complexity→tier."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Any

import pytest

from loompa.agents.dryrun import dry_run_script, role_of
from loompa.agents.inspector import grade
from loompa.agents.product_owner import CLASSIFY_SYSTEM
from loompa.comms import FounderAnswer
from loompa.config import default_config
from loompa.engine import PHASES, Complexity, Scheduler, Stage, StoryKind, build_route, load_state
from loompa.engine.phases import ensure_route
from loompa.engine.state import StoryState
from loompa.factory import Factory
from loompa.llm import Message, ModelRouter, ToolCall
from test_engine import factory, make_ctx, seed_story, tool_results  # noqa: F401

Script = Callable[[str, list[Message], list[dict[str, Any]] | None], Any]


def per_story(fn: Callable[[str, list[Message]], Any]) -> Callable[[str, list[Message]], Any]:
    """A test's answer for one story's classification also answers the sprint's batch
    (ADR-0076): each story of the batch is asked to `fn` as if alone. `None` = the dry-run's."""

    def answer(model: str, messages: list[Message]) -> Any:
        if "Classify the sprint's stories" not in messages[0].content:
            out = fn(model, messages)
            return out if out is not None else dry_run_script(model, messages, None)
        stories = []
        for chunk in re.split(r"(?m)^(?=# Story )", messages[-1].content):
            m = re.match(r"# Story ([A-Z]{1,3}-\d+[A-Z]?):", chunk)
            if not m:
                continue
            alone = [Message(role="system", content=CLASSIFY_SYSTEM), Message(role="user", content=chunk)]
            out = fn(model, alone)
            if out is None:
                out = dry_run_script(model, alone, None)
            stories.append({**json.loads(out), "id": m.group(1)})
        return json.dumps({"stories": stories})

    return answer


def scripted(overrides: dict[str, Callable[[str, list[Message]], Any]]) -> Script:
    """Dry-run behaviour for every role except the ones overridden (keyed by role marker). The
    Product Owner's classification is keyed `classify`, apart from his reviews."""

    def script(model: str, messages: list[Message], tools: list[dict[str, Any]] | None) -> Any:
        role = role_of(messages)
        if role == "product_owner" and "Classify the" in messages[0].content:
            fn = overrides.get("classify")
            return per_story(fn)(model, messages) if fn else dry_run_script(model, messages, tools)
        fn = overrides.get(role)
        return fn(model, messages) if fn else dry_run_script(model, messages, tools)

    return script


def good_worker(model: str, messages: list[Message]) -> Any:
    if not tool_results(messages):
        return [
            ToolCall(
                "w1",
                "write_file",
                {
                    "path": "tests/test_new.py",
                    "content": 'def test_new():\n    assert len("ok") == 2\n',
                },
            )
        ]
    return [ToolCall("w2", "done", {"summary": "teste escrito"})]


# ------------------------------------------------------------------ routes as data


def test_routes_by_kind_and_complexity():
    assert build_route("feature", "STANDARD") == [
        "intake",
        "spec",
        "spec_review",
        "plan",
        "plan_review",
        "dev",
        "test",
        "review",
    ]
    assert "spec_review" in build_route(StoryKind.FEATURE, Complexity.SIMPLE)
    assert "spec_review" in build_route(StoryKind.BUGFIX, Complexity.STANDARD)
    assert "spec_review" in build_route(StoryKind.BUGFIX, Complexity.COMPLEX)
    assert all(p in PHASES for p in build_route("research", "COMPLEX"))
    assert {p.owner for p in PHASES.values()} >= {"master", "product", "product_owner", "worker"}
    assert PHASES["spec"].reviewer == "product_owner" and PHASES["test"].description


def test_legacy_state_without_route_resumes_from_its_stage():
    state = StoryState(story_id="S-9", title="antiga", stage=Stage.DEV)
    ensure_route(state)
    assert state.phase == "dev" and state.next_phase() == "test"
    state.hand_off("olhe o cache", phase="test")
    assert state.handoff_from("spec_review", "test") == "[test] olhe o cache"


def test_complexity_steers_the_tier():
    router = ModelRouter(default_config())
    assert router.candidates("product")[0] == "tier2"
    assert router.candidates("product", complexity="COMPLEX")[0] == "tier1"
    assert router.candidates("worker", complexity="COMPLEX")[0] == "tier2"  # only review roles lift
    assert router.candidates("master", complexity="SIMPLE")[0] == "tier2"
    assert router.candidates("master", tier_override="tier1", complexity="SIMPLE")[0] == "tier1"


# ------------------------------------------------------------------- intake / epic


async def test_intake_classifies_and_does_not_split(factory: Factory):
    def master(model: str, messages: list[Message]) -> Any:
        if "Classify the story" in messages[0].content:
            big = "Plataforma completa" in messages[-1].content
            return json.dumps(
                {
                    "kind": "bugfix" if "corrigir" in messages[-1].content.lower() else "feature",
                    "complexity": "COMPLEX" if big else "SIMPLE",
                    "reason": "teste",
                }
            )
        return dry_run_script(model, messages, None)

    ctx = make_ctx(factory, scripted({"classify": master}), dry_run=True)
    epic = seed_story(ctx, "Plataforma completa", "cadastro, cobrança e relatórios")
    small = seed_story(ctx, "Corrigir acento no título")
    done = await Scheduler(ctx).run()
    parent = load_state(ctx, epic)
    assert parent.stage == Stage.AWAITING_FOUNDER
    assert "children" not in parent.extra
    assert parent.kind == StoryKind.FEATURE and parent.complexity == Complexity.COMPLEX
    kids = [s for s in ctx.store.list_stories(factory.slug) if s.get("origin") == "epic"]
    assert len(kids) == 0
    assert sorted(done) == sorted([small, epic])
    s = load_state(ctx, small)
    assert s.kind == StoryKind.BUGFIX and s.complexity == Complexity.SIMPLE
    assert "spec_review" in s.route and s.stage == Stage.AWAITING_FOUNDER
    await ctx.aclose()


# ---------------------------------------------------------------------- spec review


async def test_spec_review_rejects_once_then_product_rewrites(factory: Factory):
    seen_reviews = {"n": 0}
    product_prompts: list[str] = []

    def po(model: str, messages: list[Message]) -> Any:
        seen_reviews["n"] += 1
        if seen_reviews["n"] == 1:
            return json.dumps(
                {
                    "approved": False,
                    "unsupported": ["Dado o sistema, quando exporta PDF, então funciona"],
                    "missing": [],
                    "notes": "ninguém pediu PDF",
                }
            )
        return json.dumps({"approved": True, "unsupported": [], "missing": [], "notes": "ok"})

    def product(model: str, messages: list[Message]) -> Any:
        product_prompts.append(messages[-1].content)
        return dry_run_script(model, messages, None)

    ctx = make_ctx(factory, scripted({"product_owner": po, "product": product}), dry_run=True)
    sid = seed_story(ctx, "Exportar CSV")
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    assert state.stage == Stage.AWAITING_FOUNDER and state.spec_review_rounds == 2
    assert len(product_prompts) == 2 and "ninguém pediu PDF" in product_prompts[1]
    assert "PDF" not in product_prompts[0]
    types = [e["type"] for e in ctx.store.events_since(0, limit=10_000)]
    assert types.count("spec.rejected") == 1 and types.count("spec.approved") == 1
    await ctx.aclose()


# ------------------------------------------------------------------- graded QA gate


def test_grade_rules():
    assert grade(True, [], True) == "PASS"
    assert grade(True, [{"severity": "low"}], True) == "CONCERNS"
    assert grade(True, [{"severity": "medium"}, {"severity": "high"}], True) == "WAIVED"
    assert grade(False, [{"severity": "high"}], True) == "FAIL"
    assert grade(True, [], False) == "FAIL"


def inspector_with(findings: list[dict[str, str]]) -> Callable[[str, list[Message]], Any]:
    def fn(model: str, messages: list[Message]) -> Any:
        return json.dumps({"criteria": [], "findings": findings, "summary": "revisado"})

    return fn


@pytest.mark.parametrize("answer", ["fix", "waive"])
async def test_waived_verdict_asks_the_founder(factory: Factory, answer: str):
    calls = {"inspector": 0}

    def inspector(model: str, messages: list[Message]) -> Any:
        if "## Finding\n" in messages[-1].content:  # the second reading (plan 20.7): it confirms
            return json.dumps({"confirmed": True, "reason": "confirmado"})
        calls["inspector"] += 1
        findings = (  # it survives the Worker's self-healing round, so the founder decides
            [
                {
                    "prefix": "SEC",
                    "severity": "high",
                    "file": "tests/test_new.py",
                    "text": "senha gravada em texto puro",
                }
            ]
            if calls["inspector"] <= 2
            else []
        )
        return inspector_with(findings)(model, messages)

    ctx = make_ctx(factory, scripted({"worker": good_worker, "inspector": inspector}))
    sid = seed_story(ctx, "Login")
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    assert state.stage == Stage.AWAITING_FOUNDER and state.blocked_reason == "waiver"
    assert state.qa_verdict == "WAIVED" and state.qa_findings[0]["id"] == "SEC-1"
    msg = ctx.store.get_message(state.blocked_message_id)
    assert msg.kind == "decision" and msg.executive_audit() == []
    assert [o.key for o in msg.options] == ["fix", "waive", "drop"]
    assert "senha gravada em texto puro" in msg.context
    state = await Scheduler(ctx).aanswer(msg.id, FounderAnswer(option_key=answer))
    if answer == "fix":
        assert state.stage == Stage.DEV and state.phase == "dev"
        assert "Inspector found" in state.failure_history[-1]
        await Scheduler(ctx).run()
        final = load_state(ctx, sid)
        assert final.blocked_reason == "delivery" and final.qa_verdict == "PASS"
        assert calls["inspector"] == 3
    else:
        assert state.stage == Stage.REVIEW and state.phase == "review"
        await Scheduler(ctx).run()
        final = load_state(ctx, sid)
        assert final.blocked_reason == "delivery" and final.qa_verdict == "WAIVED"
        assert any(learn["kind"] == "risk" for learn in final.learnings)
        # the accepted risk waits in the batch for the sprint's close, not for this delivery
        # (plan 20.12): no decision is offered and no card is filed yet
        delivery = ctx.store.get_message(final.blocked_message_id)
        assert delivery.decisions == [] and final.finding_cards == []
        queued = [r["title"] for r in ctx.store.list_learnings() if r["lane"] == "batch"]
        assert "Risco aceito pelo Founder" in queued
    await ctx.aclose()


async def test_concerns_ship_and_feed_kaizen(factory: Factory):
    findings = [
        {
            "prefix": "perf",
            "severity": "medium",
            "text": "consulta sem índice em tests/test_new.py",
        },
        {"prefix": "TEST", "severity": "low", "file": "tests/test_new.py", "text": "nome vago"},
        {"prefix": "ARCH", "severity": "medium", "file": "outro.py", "text": "fora do diff"},
    ]
    ctx = make_ctx(
        factory, scripted({"worker": good_worker, "inspector": inspector_with(findings)})
    )
    sid = seed_story(ctx, "Relatório")
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    assert state.blocked_reason == "delivery" and state.qa_verdict == "CONCERNS"
    # the nit and the finding about a file outside the change are dropped as noise; the file
    # named only in the text anchors the other one
    assert state.qa_findings == [
        {
            "id": "PERF-1",
            "prefix": "PERF",
            "severity": "medium",
            "file": "tests/test_new.py",
            "text": "consulta sem índice em tests/test_new.py",
        }
    ]
    cards = [s for s in ctx.store.list_stories(factory.slug) if s["origin"] == "kaizen"]
    assert cards == []  # a medium finding waits for the sprint's close (plan 20.13)
    queued = [r for r in ctx.store.list_learnings() if r["lane"] == "batch"]
    assert len(queued) == 1 and "PERF-1" in queued[0]["title"]
    assert any(r["kind"] == "opportunity" for r in ctx.store.list_learnings())
    # the reservation got one Worker round before the founder was asked (Founder, 29/10)
    assert sum("reservations to settle" in h for h in state.failure_history) == 1
    await ctx.aclose()


# --------------------------------------------------------------------------- DoD


async def test_dod_check_reruns_an_incomplete_task(factory: Factory):
    worker_calls: list[str] = []
    dod_calls = {"n": 0}

    def worker(model: str, messages: list[Message]) -> Any:
        worker_calls.append(messages[-1].content if messages[-1].role == "user" else "tool")
        if not tool_results(messages):
            return [
                ToolCall(
                    "w1",
                    "write_file",
                    {
                        "path": "tests/test_dod.py",
                        "content": 'def test_dod():\n    assert len("ok") == 2\n',
                    },
                )
            ]
        return [ToolCall("w2", "done", {"summary": "feito"})]

    def dod(model: str, messages: list[Message]) -> Any:
        dod_calls["n"] += 1
        assert "```diff" in messages[-1].content and "test_dod" in messages[-1].content
        if dod_calls["n"] == 1:
            return json.dumps({"complete": False, "missing": ["faltou o caso de erro"]})
        return json.dumps({"complete": True, "missing": []})

    ctx = make_ctx(factory, scripted({"worker": worker, "dod": dod}))
    sid = seed_story(ctx, "Com DoD")
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    assert state.blocked_reason == "delivery"
    assert dod_calls["n"] == 1  # the follow-up run is not re-checked
    followups = [c for c in worker_calls if "faltou o caso de erro" in c]
    # it goes on in the task's own conversation, which ended on `done`
    assert followups and "What the task's checks found" in followups[0]
    types = [e["type"] for e in ctx.store.events_since(0, limit=10_000)]
    assert types.count("worker.dod_incomplete") == 1
    await ctx.aclose()


async def test_dod_counts_what_an_earlier_task_already_committed(factory: Factory):
    """`contas` S-005: T5 deleted a file, T6 (remove it and commit) found nothing new to change
    and the self-check, reading only uncommitted work, sent it into a whole follow-up round."""
    seen: list[str] = []

    def architect(model: str, messages: list[Message]) -> Any:
        return json.dumps(
            {
                "approach": "duas tarefas",
                "files": ["tests/"],
                "contracts": "",
                "risks": [],
                "tasks": ["Criar tests/test_a.py", "Garantir que tests/test_a.py existe"],
                "adr_proposal": "",
            }
        )

    def worker(model: str, messages: list[Message]) -> Any:
        task = next(m.content for m in messages if m.role == "user")
        if not tool_results(messages) and "Criar" in task:
            return [
                ToolCall(
                    "w1",
                    "write_file",
                    {
                        "path": "tests/test_a.py",
                        "content": 'def test_a():\n    assert len("ok") == 2\n',
                    },
                )
            ]
        return [ToolCall("w2", "done", {"summary": "feito"})]

    def dod(model: str, messages: list[Message]) -> Any:
        seen.append(messages[-1].content)
        return json.dumps({"complete": True, "missing": []})

    ctx = make_ctx(factory, scripted({"architect": architect, "worker": worker, "dod": dod}))
    sid = seed_story(ctx, "Duas tarefas")
    await Scheduler(ctx).run()
    assert load_state(ctx, sid).blocked_reason == "delivery"
    types = [e["type"] for e in ctx.store.events_since(0, limit=10_000)]
    assert types.count("worker.dod_incomplete") == 0
    assert len(seen) == 2  # T2 was judged, not rejected unseen for an empty diff
    assert "no new change in this task" in seen[1] and "test_a.py" in seen[1]
    await ctx.aclose()


# --------------------------------------------------------- separation of duties (7.4)


def test_no_phase_is_reviewed_by_its_own_owner():
    from loompa.engine.phases import Phase, PhaseError, register

    assert all(p.reviewer != p.owner for p in PHASES.values())
    assert PHASES["dev"].owner == "worker" and PHASES["test"].owner == "inspector"
    assert PHASES["plan"].reviewer == "product_owner"
    with pytest.raises(PhaseError):
        register(Phase("self_review", PHASES["dev"].node, Stage.DEV, "worker", reviewer="worker"))
    assert "self_review" not in PHASES


async def test_what_a_task_reports_reaches_the_later_tasks(factory: Factory):  # noqa: F811
    """tamagotchi S-105 (13/10): T1's inventory lived only in its conversation, T3 could not read
    it and asked the founder for a list the founder did not have."""
    seen: list[str] = []

    def architect(model: str, messages: list[Message]) -> Any:
        out = dry_run_script(model, messages, None)
        if isinstance(out, str) and '"tasks"' in out:
            plan = json.loads(out)
            plan["tasks"] = [
                {"task": "Inventariar os casos repetidos em loompa_dryrun/a.md", "verify": "pytest"},
                {"task": "Cortar os casos do inventário em loompa_dryrun/b.md", "verify": "pytest"},
            ]
            return json.dumps(plan)
        return out

    def worker(model: str, messages: list[Message]) -> Any:
        user = next(m.content for m in messages if m.role == "user")
        n = "1" if "# Task T1" in user else "2"
        if not tool_results(messages):
            seen.append(user)
            return [ToolCall("w1", "write_file", {"path": f"loompa_dryrun/t{n}.md", "content": n})]
        summary = "inventário: casca.test.js linhas 10-40 e presente.test.js linhas 5-9"
        return [ToolCall("w2", "done", {"summary": summary if n == "1" else "cortado"})]

    ctx = make_ctx(factory, scripted({"architect": architect, "worker": worker}), dry_run=True)
    sid = seed_story(ctx, "Juntar testes repetidos")
    await Scheduler(ctx).run()
    second = [u for u in seen if "# Task T2" in u]
    assert second and "What earlier tasks of this story reported" in second[0]
    assert "casca.test.js linhas 10-40" in second[0]
    assert "inventário" in load_state(ctx, sid).extra["task_notes"]["1"]
    await ctx.aclose()


async def test_a_report_task_with_no_diff_is_done_by_its_summary(factory: Factory):  # noqa: F811
    """S-105 T1 ("registrar a linha de base e o inventário, nenhum arquivo do repositório") was
    refused for "no code change"; a code task with no diff still is."""
    from loompa.agents.worker import WorkerAgent

    ctx = make_ctx(factory, scripted({}))
    sid = seed_story(ctx, "Inventário")
    wt = ctx.worktrees.create(sid, title="Inventário")
    st = load_state(ctx, sid)
    w = WorkerAgent(ctx)
    report = "Registrar a linha de base e refazer o inventário (relatório, nenhum arquivo do repositório)"
    found = "linha de base: 1041 testes; repetidos: casca.test.js 10-40, presente.test.js 5-9"
    assert await w._dod_check(st, wt, report, found) == []
    assert await w._dod_check(st, wt, "Ajustar loompa_dryrun/x.md", "feito") == [
        "no code change was made for this task"
    ]
    await ctx.aclose()


def test_the_story_files_since_an_approval_leave_the_base_out(tmp_path):
    """After an approval, a delivery whose own commits since then touch only tests goes on
    without asking again (tamagotchi S-079, 13/10); the base merged in does not count."""
    import subprocess

    from loompa.engine.graph import _head, _story_files_since

    def git(*a: str) -> None:
        subprocess.run(["git", *a], cwd=tmp_path, check=True, capture_output=True)

    git("init", "-q", "-b", "main")
    git("config", "user.email", "t@t")
    git("config", "user.name", "t")
    (tmp_path / "app.js").write_text("1")
    git("add", "-A")
    git("commit", "-qm", "base")
    git("checkout", "-qb", "story")
    (tmp_path / "app.js").write_text("2")
    git("commit", "-qam", "story code")
    approved = _head(tmp_path)
    git("checkout", "-q", "main")
    (tmp_path / "other.js").write_text("x")
    git("add", "-A")
    git("commit", "-qm", "another story")
    git("checkout", "-q", "story")
    git("merge", "-q", "--no-edit", "main")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "app.test.js").write_text("t")
    git("add", "-A")
    git("commit", "-qm", "fit the tests")
    assert _story_files_since(tmp_path, approved) == ["tests/app.test.js"]
    assert _story_files_since(tmp_path, "") is None
