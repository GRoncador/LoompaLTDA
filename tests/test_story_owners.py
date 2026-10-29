"""Tests for the owners of the risk and study markers (ADR-0055, Etapa 7 of the October plan).

Validates:
1. `personal` puts Compliance's spec review after the Product Owner's, on every route with a spec.
2. `study` puts the Analyst's research and report before the spec, and the stage they project to.
3. `analytics` is a research story only, and Metrics investigates it without the web.
4. Compliance's verdict: a spec with no personal data is never sent back; required items are.
5. The dry-run answers for both new roles, and a personal and a study story run end to end.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from loompa.agents.compliance import ComplianceAgent
from loompa.agents.dryrun import dry_run_script, role_of
from loompa.agents.metrics import MetricsAgent
from loompa.agents.toolbox import MEMORY_TOOL, PROFILES, READ_TOOLS, SPEC_DIRS, profile_for
from loompa.engine import Scheduler, Stage, StoryKind, load_state
from loompa.engine.graph import node_compliance_review
from loompa.engine.phases import (
    BASE_ROUTE,
    PHASES,
    build_route,
    has_route,
    phase_stage,
)
from loompa.factory import Factory
from loompa.llm import Message
from test_engine import factory, make_ctx, seed_story  # noqa: F401


def test_personal_marker_puts_compliance_after_the_spec_review():
    route = build_route("code", markers=["personal"])
    i = route.index("spec_review")
    assert route[i + 1] == "compliance_review"
    assert route.index("compliance_review") < route.index("plan")
    assert "compliance_review" not in build_route("code")


def test_personal_marker_reaches_every_route_with_a_spec_and_not_research():
    assert "compliance_review" in build_route("design", markers=["personal"])
    assert "compliance_review" in build_route("docs", markers=["personal"])
    assert "compliance_review" not in build_route("research", markers=["personal"])


def test_study_marker_researches_before_the_spec_on_every_route_with_a_spec():
    route = build_route("code", markers=["study"])
    assert route[:4] == ["intake", "research", "report", "spec"]
    assert build_route("docs", markers=["study"])[:4] == ["intake", "research", "report", "spec"]
    assert build_route("research", markers=["study"]) == build_route("research")


def test_study_phases_project_to_the_spec_column_for_code_and_bugfix():
    assert phase_stage("research", "code") == Stage.SPEC
    assert phase_stage("report", "bugfix") == Stage.SPEC
    # the research route keeps its own columns: research is planning, report is execution
    assert phase_stage("report", "research") == PHASES["report"].stage


def test_analytics_is_a_research_story_only():
    assert has_route("research", ["analytics"])
    assert not has_route("code", ["analytics"])
    assert not has_route("docs", ["analytics"])
    assert "analytics" not in str(BASE_ROUTE)


def test_compliance_and_metrics_have_their_own_tool_profiles():
    assert profile_for("compliance").memory_kinds  # reads client contracts (RESTRICTED_KINDS)
    metrics = PROFILES["metrics"]
    assert metrics.tools == READ_TOOLS | {MEMORY_TOOL}  # repository and memory, no web
    assert metrics.write_paths == SPEC_DIRS  # the spec folder only


def test_compliance_verdict_without_personal_data_is_never_held(factory: Factory):  # noqa: F811
    ctx = make_ctx(factory, dry_run_script)
    agent = ComplianceAgent(ctx)
    sid = seed_story(ctx, "Relatório interno sem dados de pessoas")
    st = load_state(ctx, sid)
    res = agent._result(st, {"personal_data": [], "required": ["critério 2 sem base legal"]})
    assert res.ok, "a spec with no personal data cannot be sent back for a missing basis"


def test_compliance_verdict_holds_required_items_and_keeps_concerns(factory: Factory):  # noqa: F811
    ctx = make_ctx(factory, dry_run_script)
    agent = ComplianceAgent(ctx)
    sid = seed_story(ctx, "Cadastro com CPF")
    st = load_state(ctx, sid)
    res = agent._result(
        st,
        {
            "personal_data": ["CPF", "e-mail"],
            "required": ["critério 3: prazo de guarda do CPF"],
            "concerns": ["transferência para o gateway de pagamento"],
        },
    )
    assert not res.ok
    assert "prazo de guarda" in res.summary
    assert "transferência" in res.summary


async def test_compliance_node_rewrites_once_then_lets_the_story_go(
    factory: Factory,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
):
    ctx = make_ctx(factory, dry_run_script)
    sid = seed_story(ctx, "Cadastro com CPF")
    st = load_state(ctx, sid)
    st.route = build_route("code", markers=["personal"])
    st.phase = "compliance_review"
    always_required = {"personal_data": ["CPF"], "required": ["falta prazo"], "concerns": []}

    async def held(self: ComplianceAgent, state: Any) -> Any:  # noqa: ANN401
        return self._result(state, always_required)

    monkeypatch.setattr(ComplianceAgent, "review_spec", held)
    st = await node_compliance_review(ctx, st)
    assert st.phase == "spec" and "compliance_review" in st.handoff  # one rewrite
    st.phase = "compliance_review"  # the spec and its review run again before this comes back
    st = await node_compliance_review(ctx, st)
    assert st.phase == "plan"  # the second round lets it go, with the concerns attached
    assert "falta prazo" in st.review_notes


def test_dry_run_answers_both_new_roles():
    compliance = [
        Message("system", "<!-- role:compliance -->\nYou are the Compliance Loompa of an autonomous x"),
        Message("user", "# Story SF-1: x"),
    ]
    data = json.loads(dry_run_script("m", compliance, None))
    assert data["required"] == [] and "summary" in data

    metrics = [
        Message("system", "<!-- role:metrics -->\nYou are the Metrics Loompa of an autonomous x"),
        Message("user", "# Story SR-1: quantos usam o produto"),
    ]
    data = json.loads(dry_run_script("m", metrics, None))
    assert data["findings"] and data["needs_decision"] is False


async def test_personal_story_runs_compliance_and_delivers(factory: Factory):  # noqa: F811
    def script(model: str, messages: list[Message], tools: Any) -> Any:  # noqa: ANN401
        role = role_of(messages)
        if role == "product_owner" and "Classify the story" in messages[0].content:
            return json.dumps(
                {
                    "kind": "code",
                    "complexity": "STANDARD",
                    "markers": ["personal"],
                    "screen": False,
                    "reason": "guarda e-mail do cliente",
                }
            )
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "Guardar e-mail do cliente no cadastro")
    await Scheduler(ctx).run()
    st = load_state(ctx, sid)
    assert "compliance_review" in st.route
    assert st.handoff.get("compliance_review") is None
    assert st.blocked_reason == "delivery"  # it went through compliance and reached the founder


async def test_study_story_writes_research_before_the_spec(factory: Factory):  # noqa: F811
    def script(model: str, messages: list[Message], tools: Any) -> Any:  # noqa: ANN401
        role = role_of(messages)
        if role == "product_owner" and "Classify the story" in messages[0].content:
            return json.dumps(
                {
                    "kind": "code",
                    "complexity": "STANDARD",
                    "markers": ["study"],
                    "screen": False,
                    "reason": "precisa de regra de um fornecedor",
                }
            )
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "Integrar com o gateway de pagamento")
    await Scheduler(ctx).run()
    st = load_state(ctx, sid)
    assert st.route[:4] == ["intake", "research", "report", "spec"]
    assert (ctx.root / ".loompa" / "specs" / sid / "research.md").is_file()


async def test_analytics_story_is_researched_by_metrics_without_the_web(factory: Factory):  # noqa: F811
    def script(model: str, messages: list[Message], tools: Any) -> Any:  # noqa: ANN401
        role = role_of(messages)
        if role == "product_owner" and "Classify the story" in messages[0].content:
            return json.dumps(
                {
                    "kind": "research",
                    "complexity": "STANDARD",
                    "markers": ["analytics"],
                    "screen": False,
                    "reason": "medir uso",
                }
            )
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "Quantas pessoas usaram o produto na última semana")
    await Scheduler(ctx).run()
    st = load_state(ctx, sid)
    assert st.kind == StoryKind.RESEARCH
    assert st.extra["research"]["web_used"] is False
    assert st.blocked_reason == "delivery"
    assert MetricsAgent.role == "metrics"
