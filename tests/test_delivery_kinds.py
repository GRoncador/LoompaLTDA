"""Tests for Delivery Kinds and Risk Markers (ADR-0052, Etapa 4).

Validates:
1. 5 Delivery kinds in StoryKind (feature, bugfix, design, docs, research) and 4 risk markers.
2. Migration of legacy kinds (infra, security, upkeep, debt) to feature with markers.
3. Routes for each kind and universal retention of spec_review for stories with spec (ADR-0053 §4).
4. Preflight escalation when schema/security/infra markers are present or detected at plan.
5. Inspector SEC- rubric blocking with WAIVED when story has security marker.
6. Execution of docs and design stories through the pipeline to review delivery.
7. Validation of kind and route at intake.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from loompa.agents.dryrun import dry_run_script, role_of
from loompa.agents.inspector import grade
from loompa.comms import FounderAnswer
from loompa.engine import (
    Complexity,
    Scheduler,
    Stage,
    StoryKind,
    StoryMarker,
    StoryState,
    build_route,
    has_route,
    load_state,
)
from loompa.engine.phases import BASE_ROUTE, DESIGN_ROUTE, DOCS_ROUTE, RESEARCH_ROUTE
from loompa.factory import Factory
from loompa.llm import Message
from loompa.store import Store
from test_engine import PYTEST_CMD, factory, make_ctx, seed_story  # noqa: F401


def test_story_kind_and_story_marker_enums():
    """ADR-0052 §1 & §2: exactly 5 delivery kinds and 4 risk markers."""
    assert {k.value for k in StoryKind} == {"code", "bugfix", "design", "docs", "research"}
    assert StoryKind.CODE == "code"
    assert StoryKind.FEATURE == "code"
    # ADR-0052 §2 set four; ADR-0055 adds the owners' markers: personal, study, analytics
    assert {m.value for m in StoryMarker} == {
        "schema", "security", "infra", "debt", "personal", "study", "analytics",
    }
    # Legacy kinds are no longer members of StoryKind
    for legacy in ("infra", "security", "upkeep", "debt"):
        assert legacy not in {k.value for k in StoryKind}


def test_routes_for_all_delivery_kinds():
    """ADR-0052 §3 & ADR-0053 §4: every kind has a route, with spec_review retained for specs."""
    # code & bugfix
    code_route = build_route(StoryKind.CODE, Complexity.STANDARD)
    assert code_route == BASE_ROUTE
    assert "spec_review" in code_route
    assert "plan" in code_route and "dev" in code_route and "test" in code_route

    # simple also retains spec_review (ADR-0053 §4)
    simple_route = build_route(StoryKind.CODE, Complexity.SIMPLE)
    assert "spec_review" in simple_route

    # research: intake -> research -> report -> research_review
    res_route = build_route(StoryKind.RESEARCH, Complexity.STANDARD)
    assert res_route == RESEARCH_ROUTE
    assert res_route == ["intake", "research", "report", "research_review"]
    assert "spec_review" not in res_route
    assert "report" in res_route

    # design: intake -> spec -> spec_review -> design -> design_review -> review
    des_route = build_route(StoryKind.DESIGN, Complexity.STANDARD)
    assert des_route == DESIGN_ROUTE
    assert "spec_review" in des_route
    assert "plan" not in des_route and "dev" not in des_route and "test" not in des_route

    # docs: intake -> spec -> spec_review -> write -> docs_review -> review
    doc_route = build_route(StoryKind.DOCS, Complexity.STANDARD)
    assert doc_route == DOCS_ROUTE
    assert "spec_review" in doc_route
    assert "plan" not in doc_route and "dev" not in doc_route and "test" not in doc_route


def test_stage_mapping_per_delivery_kind():
    """Design in pure design story projects to DEV and REVIEW; in feature stories to SPEC."""
    from loompa.engine.phases import phase_stage

    # Pure design story: deliverable generated at design (DEV) and verified at design_review (REVIEW)
    assert phase_stage("design", StoryKind.DESIGN) == Stage.DEV
    assert phase_stage("design_review", StoryKind.DESIGN) == Stage.REVIEW

    # Code story with screens: design is visual specification before plan/dev
    assert phase_stage("design", StoryKind.CODE) == Stage.SPEC
    assert phase_stage("design_review", StoryKind.CODE) == Stage.SPEC

    # Research story: research is SPEC, report is DEV, research_review is REVIEW
    assert phase_stage("research", StoryKind.RESEARCH) == Stage.SPEC
    assert phase_stage("report", StoryKind.RESEARCH) == Stage.DEV
    assert phase_stage("research_review", StoryKind.RESEARCH) == Stage.REVIEW

    # Docs story: write is DEV, docs_review is REVIEW
    assert phase_stage("write", StoryKind.DOCS) == Stage.DEV
    assert phase_stage("docs_review", StoryKind.DOCS) == Stage.REVIEW


def test_has_route_validation():
    """ADR-0052 §4: has_route validates kinds and marker compatibility."""
    for kind in StoryKind:
        assert has_route(kind, [])
        assert has_route(kind.value, [])

    # Code markers are valid for feature and bugfix
    assert has_route(StoryKind.FEATURE, ["schema", "security"])
    assert has_route(StoryKind.BUGFIX, ["infra"])

    # Non-code kinds cannot have code markers like schema
    assert not has_route(StoryKind.RESEARCH, ["schema"])
    assert not has_route(StoryKind.DESIGN, ["schema"])
    assert not has_route(StoryKind.DOCS, ["schema"])

    # Invalid kinds have no route
    assert not has_route("infra", [])
    assert not has_route("security", [])
    assert not has_route("unknown", [])


def test_risk_markers_trigger_preflight():
    """ADR-0052 §2 & §3: schema, security and infra markers trigger preflight."""
    base = build_route(StoryKind.FEATURE, Complexity.STANDARD)
    assert "preflight" not in base

    for marker in ("schema", "security", "infra"):
        route = build_route(StoryKind.FEATURE, Complexity.STANDARD, markers=[marker])
        assert "preflight" in route
        assert route.index("preflight") == route.index("dev") - 1

    # debt alone does not trigger preflight
    debt_route = build_route(StoryKind.FEATURE, Complexity.STANDARD, markers=["debt"])
    assert "preflight" not in debt_route


def test_legacy_story_migration_in_state_and_store(tmp_path: Path):
    """ADR-0052 §5: legacy kinds are migrated on load in state.from_row and store."""
    store = Store(tmp_path / "test.db")

    legacy_rows = [
        {"id": "SI-001", "kind": "infra", "state": {"kind": "infra", "markers": []}},
        {"id": "SS-001", "kind": "security", "state": {"kind": "security", "markers": []}},
        {"id": "SU-001", "kind": "upkeep", "state": {"kind": "upkeep", "markers": []}},
        {"id": "ST-001", "kind": "debt", "state": {"kind": "debt", "markers": []}},
    ]

    for r in legacy_rows:
        store.upsert_story(
            {
                "id": r["id"],
                "factory": "demo",
                "title": f"Test {r['id']}",
                "stage": "BACKLOG",
                "state": r["state"],
                "kind": r["kind"],
            }
        )

    # store._hydrate migrates state
    infra_s = store.get_story("SI-001")
    assert infra_s["state"]["kind"] == "feature"
    assert "infra" in infra_s["state"]["markers"]

    sec_s = store.get_story("SS-001")
    assert sec_s["state"]["kind"] == "feature"
    assert "security" in sec_s["state"]["markers"]

    upk_s = store.get_story("SU-001")
    assert upk_s["state"]["kind"] == "feature"

    dbt_s = store.get_story("ST-001")
    assert dbt_s["state"]["kind"] == "feature"
    assert "debt" in dbt_s["state"]["markers"]

    # StoryState.from_row migrates state
    st_infra = StoryState.from_row(infra_s)
    assert st_infra.kind == StoryKind.FEATURE
    assert st_infra.has_marker("infra")

    st_sec = StoryState.from_row(sec_s)
    assert st_sec.kind == StoryKind.FEATURE
    assert st_sec.has_marker("security")


def test_inspector_blocks_sec_rubric_with_waived_when_security_marker_present():
    """ADR-0052 §2 & §4: SEC- findings block with WAIVED when story has security marker."""
    finding_sec = {
        "id": "SEC-001",
        "severity": "medium",
        "text": "Possível falha de validação de token.",
    }

    # Without security marker: medium finding yields CONCERNS
    verdict = grade(
        criteria_ok=True,
        findings=[finding_sec],
        tooling_ok=True,
        markers=[],
    )
    assert verdict == "CONCERNS"

    # With security marker: SEC- finding yields WAIVED
    verdict_sec = grade(
        criteria_ok=True,
        findings=[finding_sec],
        tooling_ok=True,
        markers=["security"],
    )
    assert verdict_sec == "WAIVED"


async def test_docs_story_pipeline_execution(factory: Factory):  # noqa: F811
    """ADR-0052 §3: docs story writes documents in .loompa/ and delivers without git worktree."""

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        role = role_of(messages)
        if role == "product_owner" and "Classify the story" in messages[0].content:
            return json.dumps(
                {
                    "kind": "docs",
                    "complexity": "STANDARD",
                    "markers": [],
                    "screen": False,
                    "reason": "documento",
                }
            )
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "Escrever manual de operação")
    await Scheduler(ctx).run()

    st = load_state(ctx, sid)
    assert st.kind == StoryKind.DOCS
    assert st.route == DOCS_ROUTE
    assert st.stage == Stage.AWAITING_FOUNDER
    assert st.blocked_reason == "delivery"
    assert "doc" in st.extra
    doc_path = ctx.root / ".loompa" / st.extra["doc"]["path"]
    assert doc_path.is_file()
    assert "Documento de Simulação" in doc_path.read_text(encoding="utf-8")

    # Founder approves delivery
    await Scheduler(ctx).aanswer(st.blocked_message_id, FounderAnswer(option_key="approve"))
    st_done = load_state(ctx, sid)
    assert st_done.stage == Stage.DONE
    # approved, the document goes into git (tamagotchi SD-005, SP-036: it stayed outside)
    import subprocess

    tracked = subprocess.run(
        ["git", "ls-files", str(doc_path)], cwd=ctx.root, capture_output=True, text=True
    ).stdout
    assert tracked.strip()


async def test_design_story_pipeline_execution(factory: Factory):  # noqa: F811
    """ADR-0052 §3: design story runs design route and delivers without git code."""

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        role = role_of(messages)
        if role == "product_owner" and "Classify the story" in messages[0].content:
            return json.dumps(
                {
                    "kind": "design",
                    "complexity": "STANDARD",
                    "markers": [],
                    "screen": True,
                    "reason": "telas",
                }
            )
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "Desenhar telas do checkout")
    await Scheduler(ctx).run()

    st = load_state(ctx, sid)
    assert st.kind == StoryKind.DESIGN
    assert st.route == DESIGN_ROUTE
    # Design review blocks for founder to approve base or screens
    assert st.blocked_reason in ("design", "design_base", "delivery")


async def test_intake_self_heal_retry_success(factory: Factory):  # noqa: F811
    """ADR-0052 §4: when initial classification is incompatible, LLM retries with feedback and heals."""
    call_count = 0

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        nonlocal call_count
        role = role_of(messages)
        if role == "product_owner" and "Classify the story" in messages[0].content:
            call_count += 1
            # First call: invalid combination (research + schema)
            if call_count == 1:
                return json.dumps(
                    {
                        "kind": "research",
                        "complexity": "STANDARD",
                        "markers": ["schema"],
                        "screen": False,
                        "reason": "estudo do banco",
                    }
                )
            # Second call (retry): feedback received, model self-heals to feature + schema
            assert "Previous classification error" in messages[1].content
            return json.dumps(
                {
                    "kind": "feature",
                    "complexity": "STANDARD",
                    "markers": ["schema"],
                    "screen": False,
                    "reason": "ajuste de schema",
                }
            )
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "Migração de tabela de usuários")
    st = load_state(ctx, sid)
    from loompa.engine.graph import node_intake

    st = await node_intake(ctx, st)

    assert call_count == 2
    assert st.kind == StoryKind.FEATURE
    assert st.has_marker("schema")
    assert st.blocked_reason is None
    assert "spec_review" in st.route


async def test_intake_self_heal_retry_failure_escalates(factory: Factory):  # noqa: F811
    """ADR-0052 §4: when retry also fails, escalate to founder inbox."""
    call_count = 0

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        nonlocal call_count
        role = role_of(messages)
        if role == "product_owner" and "Classify the story" in messages[0].content:
            call_count += 1
            # Always return incompatible combination
            return json.dumps(
                {
                    "kind": "research",
                    "complexity": "STANDARD",
                    "markers": ["schema"],
                    "screen": False,
                    "reason": "estudo do banco",
                }
            )
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "Migração estranha")
    st = load_state(ctx, sid)
    from loompa.engine.graph import node_intake

    st = await node_intake(ctx, st)

    assert call_count == 2
    # Escalated to founder
    assert st.stage == Stage.AWAITING_FOUNDER
    assert st.blocked_reason == "question"
    assert st.blocked_message_id is not None


async def test_a_document_that_ships_in_the_product_is_built_as_code(factory: Factory):  # noqa: F811
    """tamagotchi SF-005 (14/10): "Como jogar" was routed as docs; the Storyteller writes only
    under .loompa/, so como-jogar.html and its link on index.html never reached the product."""
    from loompa.engine.graph import node_write

    ctx = make_ctx(factory, dry_run_script)
    st = StoryState(story_id="SF-005", title="Página Como jogar", kind=StoryKind.DOCS)
    st.route = build_route(StoryKind.DOCS, "SIMPLE")
    st.phase = "write"
    st.acceptance = [
        "Dado o repositório, quando a raiz é listada, então existe o arquivo como-jogar.html",
        "Dado index.html, quando lido, então há um link para ./como-jogar.html",
    ]
    st = await node_write(ctx, st)
    assert st.kind == StoryKind.CODE and st.phase == "plan" and "write" not in st.route
    company = StoryState(story_id="SF-010", title="Manual", kind=StoryKind.DOCS)
    company.acceptance = ["Dado o manual da empresa, quando lido, então explica o reembolso"]
    from loompa.engine.graph import _product_files_asked

    assert _product_files_asked(company) == []
    await ctx.aclose()


def test_every_prompt_that_decides_a_kind_quotes_the_same_rule():
    """tamagotchi C-050 (14/10): the card-filing prompts said "otherwise feature", so a design
    card and three report cards were born SF- and changed kind only at intake."""
    from loompa.agents.product_owner import (
        CLASSIFY_SYSTEM,
        SPLIT_SYSTEM,
        TRIAGE_FINDINGS_SYSTEM,
        TRIAGE_REQUEST_SYSTEM,
    )
    from loompa.engine.state import KIND_RULE

    for prompt in (CLASSIFY_SYSTEM, SPLIT_SYSTEM, TRIAGE_REQUEST_SYSTEM, TRIAGE_FINDINGS_SYSTEM):
        assert KIND_RULE in prompt
        prompt.format(language="pt-BR")  # still formats: the rule carries no braces


async def test_a_card_filed_as_research_keeps_its_kind_at_intake(factory: Factory):  # noqa: F811
    from loompa.agents import ProductOwnerAgent
    from loompa.engine.graph import node_intake

    ctx = make_ctx(factory, dry_run_script, dry_run=True)
    sid = ProductOwnerAgent(ctx).add_item("Relatório sobre lembretes", kind="research").story_id
    assert sid.startswith("SR-")
    st = await node_intake(ctx, StoryState.from_row(ctx.store.get_story(sid)))
    assert st.kind == StoryKind.RESEARCH
    await ctx.aclose()
