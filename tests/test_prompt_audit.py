"""The prompt audit of 11/11 (docs/bench/AUDITORIA-PROMPTS-2026-11.md): each rule reaches the role
that acts on it once, with the material it asks about, and no prompt carries what its model never
sees (a story id, a date, a decision record by number)."""

from __future__ import annotations

import re

from loompa.agents import InspectorAgent
from loompa.agents.analyst import SYSTEM as ANALYST_SYSTEM
from loompa.agents.base import WEB_NOTE, LoompaAgent, _says_web_rules
from loompa.factory import Factory
from loompa.quality import CODE_QUALITY_HEADING, ensure_quality_section
from test_engine import factory, make_ctx  # noqa: F401


def test_the_web_rules_are_said_once():
    """C2.3: a prompt with its own web rules does not get the note that repeats them."""
    assert _says_web_rules(ANALYST_SYSTEM)
    assert _says_web_rules("You plan." + WEB_NOTE)
    assert not _says_web_rules("You plan the story.")


async def test_the_worker_reads_the_quality_rules_in_its_prompt_only(factory: Factory):  # noqa: F811
    """C2.1: the Worker's prompt quotes the six rules; the constitution's copy was a second one in
    every call."""
    ensure_quality_section(factory.paths.constitution)
    ctx = make_ctx(factory)
    agent = LoompaAgent(ctx)
    assert f"{CODE_QUALITY_HEADING}\n" in agent.grounding(6000)
    without = agent.grounding(6000, quality=False)
    assert f"{CODE_QUALITY_HEADING}\n" not in without and "## 6. Regras invioláveis" in without
    await ctx.aclose()


async def test_the_judge_reads_the_constitution_rules_it_checks_against(factory: Factory):  # noqa: F811
    """C3.2: the ARCH rule asks for a dependency the constitution does not allow; the judge now
    gets the rules, without the lessons and without the quality rules its prompt quotes."""
    ensure_quality_section(factory.paths.constitution)
    ctx = make_ctx(factory)
    rules = InspectorAgent(ctx).constitution_rules()
    assert "## 3. Bibliotecas permitidas" in rules and "## 6. Regras invioláveis" in rules
    assert CODE_QUALITY_HEADING not in rules and "Lições incorporadas" not in rules
    await ctx.aclose()


def test_no_prompt_carries_an_id_a_date_or_a_record_number():
    """Wave 0: the model never sees the story, the day or the ADR a rule came from; the reason
    is said in general and the incident stays in the ADR. A quoted id is the format of a
    reference in a JSON example, not a story."""
    from loompa.bench import registry

    leaks = re.compile(r"(?<!\")\b(?:S[FBRXDP]?|SP)-\d{3}[A-Z]?\b|\b\d{1,2}/\d{1,2}\b|\bADR-\d{4}\b")
    found = {k: m.group(0) for k, p in registry.prompts().items() if (m := leaks.search(p.render()))}
    assert found == {}


def test_the_simple_plan_names_the_test_helpers_instead_of_reading_them(tmp_path):
    """Decision 4 of the audit: the SIMPLE plan was no worse with the helpers named and read a
    fifth less per call; the Worker, which writes the tests, still gets them whole."""
    from loompa.aci import ACI
    from loompa.agents.loopguard import LoopGuard
    from loompa.agents.preload import HELPERS_HEADING, HELPERS_LISTED_HEADING, repository_context

    helpers = tmp_path / "tests" / "helpers"
    helpers.mkdir(parents=True)
    (helpers / "falsos.js").write_text("export function relogioFalso() {}\n")
    guard = LoopGuard(ACI(tmp_path))
    named = repository_context("architect", "", guard, helpers_whole=False)
    assert HELPERS_LISTED_HEADING in named and "- tests/helpers/falsos.js" in named
    assert "relogioFalso" not in named and "tests/helpers/falsos.js" not in guard._preloaded
    whole = repository_context("worker", "", LoopGuard(ACI(tmp_path)))
    assert HELPERS_HEADING in whole and "relogioFalso" in whole


def test_the_delivery_report_hears_what_each_fix_did_not_only_what_the_review_asked():
    """SP-048, finding 315: the report read the finding's suggestion as what was done."""
    from loompa.delivery_report import FIXES_KEY, facts
    from loompa.engine.state import StoryState

    state = StoryState(story_id="S-1", title="t")
    state.qa_findings = [{"id": "TEST-1", "severity": "medium", "text": "move the helper; the old test should call it"}]
    state.extra[FIXES_KEY] = ["removed the new helper's copy; each test imports the predicate"]
    lines = facts(state)
    assert any(line.startswith("What each fix round did") for line in lines)
    assert "- removed the new helper's copy; each test imports the predicate" in lines


def test_a_plural_factory_word_keeps_its_number_for_the_founder():
    from loompa.comms.executive import sanitize_for_founder

    text = sanitize_for_founder("A entrega terminou com dois commits registrados e um commit de ajuste.")
    assert "dois registros registrados" in text and "um registro de ajuste" in text


def test_the_delivered_stories_are_a_section_of_their_own_and_the_po_proposes():
    """SP-048, findings 312 and 313: the PM read a delivered story under "## Backlog" as
    waiting, and the PO said a card was retired before the founder's button."""
    from loompa.agents.product_owner import MEETING_CONTRACT
    from loompa.conversations import DeliveredCard, render_backlog

    card = DeliveredCard(id="SF-060B", title="Comemorar o aniversário", kind="code")
    text = render_backlog({}, delivered=[card])
    assert "\n## Already delivered (not in the backlog)" in text and "SF-060B" in text
    assert "never that a card was retired" in " ".join(MEETING_CONTRACT.split())


def test_a_review_that_asks_for_fixes_and_a_plan_sent_back_count_as_rework():
    """SP-048, finding 322: the sprint report told the founder "sem retrabalho" over two review
    fix rounds and two plans the checks sent back."""
    from loompa.story_loops import rework_in

    events = [
        {"type": "plan.checked", "payload": {"problems": ["sw.js lists its siblings"]}},
        {"type": "plan.checked", "payload": {"problems": []}},
        {"type": "inspector.verdict", "payload": {"verdict": "CONCERNS"}},
        {"type": "story.concerns_fix", "payload": {"findings": 1}},
        {"type": "inspector.verdict", "payload": {"verdict": "PASS"}},
    ]
    assert rework_in(events) == 2
