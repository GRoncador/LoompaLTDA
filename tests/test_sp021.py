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


def test_a_criterion_citing_a_browser_api_is_not_a_stale_name(tmp_path: Path):
    import subprocess

    from loompa.spec_rules import stale_references

    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "casca.js").write_text("export function iniciar() {}")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
    crit = ["Quando o botão é tocado, `navigator.clipboard.writeText` recebe o resumo"]
    assert stale_references(tmp_path, crit) == []
    assert stale_references(tmp_path, ["usa `contagens_velhas` em casca.js"])


def test_compliance_is_told_what_is_not_personal_data_and_the_fact_rule():
    from loompa.agents.compliance import SPEC_REVIEW_SYSTEM

    text = SPEC_REVIEW_SYSTEM.format(language="pt-BR")
    assert "is not personal data" in text and "only deletes" in text
    assert "Technical facts" in text and text.rstrip().endswith("Write the text values in pt-BR.")


def test_the_sprint_count_in_the_reply_comes_from_the_draft():
    from loompa.agents.product_owner import _true_count

    assert _true_count("• Sprint com 5 cards: tudo pronto", 4) == "• Sprint com 4 cards: tudo pronto"
    assert _true_count("Nada a contar", 4) == "Nada a contar"


def test_the_readers_own_turns_say_so():
    from loompa.conversations import Conversation, ConversationKind, Turn, render_transcript

    conv = Conversation(id="C-1", factory="f", kind=ConversationKind.MEETING)
    conv.turns = [
        Turn(who="agent", name="Product Owner Loompa", text="Duas perguntas: S-112 e SF-018?"),
        Turn(who="founder", text="sigam"),
    ]
    text = render_transcript(conv, me="Product Owner Loompa")
    assert text.startswith("You (Product Owner Loompa): Duas perguntas") and "Founder: sigam" in text
