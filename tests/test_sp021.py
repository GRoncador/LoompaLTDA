"""What tamagotchi SP-021 (16-17/10) taught, small rules checked without a model (ADR-0063)."""

from __future__ import annotations

from pathlib import Path

from loompa.agents.analyst import verified_source, web_limitation
from loompa.comms.executive import compose_research_message


def test_a_metrics_report_does_not_say_the_web_failed():
    text = web_limitation({"web": "análise de dados do produto, sem busca na web"})
    assert "não estava disponível" not in text and "sem consulta à web" in text
    assert "não consegui abrir" in web_limitation({"web": "timeout"})


def test_company_documents_count_as_sources_with_or_without_the_prefix(tmp_path: Path):
    (tmp_path / ".loompa" / "company").mkdir(parents=True)
    (tmp_path / ".loompa" / "company" / "business.md").write_text("metas")
    assert verified_source(tmp_path, "company/business.md", set())
    assert verified_source(tmp_path, ".loompa/company/business.md:3", set())
    assert not verified_source(tmp_path, "company/nada.md", set())


def test_the_research_message_is_signed_by_its_author():
    msg = compose_research_message(
        factory="f",
        story_id="SR-003",
        story_title="Cobertura",
        summary="Resumo.",
        recommendation="",
        limitations=[],
        sources=2,
        sender="Metrics Loompa",
    )
    assert msg.sender == "Metrics Loompa"
