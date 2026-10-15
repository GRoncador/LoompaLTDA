"""The request a card came from, kept as said and shown to each stage (14/10).

tamagotchi SF-010: the founder asked to build the screens approved in SF-003, the card grew a
persistence lock nobody asked for, and each stage checked against the card, not the request."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from loompa import sprint_report
from loompa.agents import ProductOwnerAgent
from loompa.backlog import TRIAGE_KEY
from loompa.engine import load_state
from loompa.factory import Factory
from loompa.origin import REQUEST_KEY, ensure_request, request_block, request_record
from test_engine import factory, make_ctx  # noqa: F401


def test_a_founders_card_keeps_their_words_not_the_rewrite():
    extra = {TRIAGE_KEY: {"original": "Implementar a tela de abertura aprovada na SF-003"}}
    ensure_request(extra, text="Tela de abertura\nCom trava de persistência nova", source="founder")
    assert extra[REQUEST_KEY]["text"] == "Implementar a tela de abertura aprovada na SF-003"
    already = {REQUEST_KEY: request_record("dito antes", "brainstorm", "C-050")}
    ensure_request(already, text="outra coisa", source="founder")
    assert already[REQUEST_KEY]["text"] == "dito antes"


def test_the_block_names_the_source_and_warns_when_the_request_is_old():
    extra = {REQUEST_KEY: request_record("Apelido na tela", "brainstorm", "C-050")}
    text = request_block(extra)
    assert "Apelido na tela" in text and "brainstorm" in text and "C-050" in text
    assert "days old" not in text and "goes beyond it" in text
    later = datetime.now(UTC) + timedelta(days=20)
    assert "20 days old" in request_block(extra, now=later)
    assert request_block({}) == ""


async def test_every_filed_card_records_its_request(factory: Factory):  # noqa: F811
    ctx = make_ctx(factory, dry_run=True)
    po = ProductOwnerAgent(ctx)
    sid = po.add_item("Exportar CSV", "o mês inteiro", origin="kaizen").story_id
    state = load_state(ctx, sid)
    assert state.extra[REQUEST_KEY]["text"] == "Exportar CSV\no mês inteiro"
    assert state.extra[REQUEST_KEY]["source"] == "kaizen"
    await ctx.aclose()


def test_the_report_tells_drift_apart_by_where_the_card_came_from():
    stories = [
        {"origin": "brainstorm", "changes_asked": 2, "spec_rejections": 1, "replans": 1},
        {"origin": "brainstorm", "changes_asked": 0, "spec_rejections": 0, "replans": 0},
        {"origin": "founder", "changes_asked": 1, "spec_rejections": 0, "replans": 0},
    ]
    out = sprint_report.drift_by_origin(stories)
    assert out["brainstorm"] == {
        "stories": 2,
        "changes_asked": 2,
        "spec_rejections": 1,
        "replans": 1,
    }
    assert out["founder"]["changes_asked"] == 1
