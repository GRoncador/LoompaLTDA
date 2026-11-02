"""Direction documents change in the conversation; deliverables stay cards (ADR-0080)."""

from __future__ import annotations

import json
import subprocess
from typing import Any

import pytest

from loompa import doc_edits
from loompa import product_docs as pd
from loompa.agents.conversation import Conversations
from loompa.agents.dryrun import dry_run_script, role_of
from loompa.agents.product_owner import ProductOwnerAgent
from loompa.company import company_dir
from loompa.conversations import ConversationKind
from loompa.engine import load_state
from loompa.llm import Message
from test_engine import factory, make_ctx, seed_story  # noqa: F401

BUSINESS = """# Modelo de negócio

## Canais
- Google Play Store, com conta de desenvolvedor.

## Custos
- Conta de desenvolvedor da Play Store: US$ 25 uma vez.
- Domínio próprio: R$ 40 por ano.

## Receita
- Uso pessoal, sem receita.
"""


def _business(ctx) -> None:
    folder = company_dir(ctx.factory.paths.loompa)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "business.md").write_text(BUSINESS, encoding="utf-8")


def test_a_section_changes_and_every_other_stays_word_for_word():
    edits, refused = pd.prepare(
        BUSINESS,
        [
            {"heading": "Canais", "after": "- Site gratuito (PWA), sem loja."},
            {"heading": "Métricas-chave", "after": "- Visitas por semana."},
            {"heading": "Receita", "remove": True},
        ],
    )
    assert not refused
    assert edits[0]["before"].startswith("## Canais\n- Google Play")  # read from the file
    new = pd.apply_sections(BUSINESS, edits)
    assert "## Canais\n- Site gratuito (PWA), sem loja." in new
    assert "## Custos\n- Conta de desenvolvedor da Play Store" in new  # untouched
    assert "## Métricas-chave\n- Visitas por semana." in new and "## Receita" not in new
    stamped = pd.stamp(new, 1, "C-112")
    assert stamped.startswith("_Versão 1 · ") and stamped.splitlines()[0].endswith("C-112_")
    assert pd.version_of(stamped) == 1
    # a second stamp replaces the line, the body keeps its sections
    again = pd.stamp(stamped, 2, "C-113")
    assert pd.version_of(again) == 2 and again.count("_Versão") == 1
    assert [s.heading for s in pd.sections(again)][:2] == ["Modelo de negócio", "Canais"]


def test_an_edit_over_text_that_changed_since_the_proposal_is_refused():
    edits, _ = pd.prepare(BUSINESS, [{"heading": "Canais", "after": "- Site."}])
    moved = BUSINESS.replace("Google Play Store", "App Store")
    with pytest.raises(pd.DocEditError):
        pd.apply_sections(moved, edits)


def test_the_boundary_a_direction_document_is_not_a_deliverable():
    assert pd.direction_target("Atualizar o business.md com o domínio gratuito") == "business"
    assert pd.direction_target("Mudar o modelo de negócio") == "business"
    assert pd.direction_target("Escrever os termos de uso do site") is None
    assert pd.direction_target("Guia do testador beta") is None
    assert pd.is_direction_path(".loompa/company/business.md")
    assert not pd.is_direction_path(".loompa/company/contracts/cliente.md")


def _triage(kind: str):
    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if "Triage the founder's request" in messages[0].content:
            return json.dumps(
                {
                    "admit": True,
                    "reason_code": "",
                    "reason": "",
                    "duplicate_of": "",
                    "title": "Atualizar documento",
                    "description": "x",
                    "kind": kind,
                    "after": "",
                }
            )
        return dry_run_script(model, messages, tools)

    return script


async def test_the_triage_turns_a_docs_card_for_a_direction_document_away(factory):  # noqa: F811
    ctx = make_ctx(factory, _triage("docs"))
    po = ProductOwnerAgent(ctx)
    refused = await po.triage_request("Atualizar o business.md: o domínio agora é gratuito")
    assert not refused.admit and refused.reason_code == "direction_doc"
    assert "muda na hora" in refused.reason
    kept = await po.triage_request("Escrever os termos de uso do site")
    assert kept.admit
    await ctx.aclose()


def _host(doc_ops: list[dict[str, Any]], impact: list[dict[str, Any]] | None = None):
    """The documents chat's Master proposes `doc_ops`; the impact check answers `impact`."""

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if "## What may depend on it" in messages[-1].content:
            return json.dumps({"proposals": impact or []})
        if role_of(messages) == "master" and "## Founder's message" in messages[-1].content:
            return json.dumps({"reply": "Preparei a edição.", "ops": doc_ops, "questions": []})
        return dry_run_script(model, messages, tools)

    return script


def _log(ctx, rel: str) -> list[str]:
    out = subprocess.run(
        ["git", "log", "--format=%s", "--", rel], cwd=ctx.root, capture_output=True, text=True
    )
    return out.stdout.splitlines()


async def test_a_decision_in_the_conversation_becomes_true_at_once(factory):  # noqa: F811
    """ADR-0080, tamagotchi C-107: "no store, a free site" took 3 docs cards over 2 sprints."""
    op = {
        "op": "doc_edit",
        "doc": "business",
        "sections": [{"heading": "Canais", "after": "- Site gratuito (PWA), sem loja."}],
        "why": "Publicação como site gratuito, sem loja",
        "decision": "Publicação sem loja: site gratuito e PWA",
    }
    ctx = make_ctx(factory, _host([op]))
    _business(ctx)
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.DOCS)
    turn = await chats.say(conv.id, "Não vamos mais para a Play Store; vai ser um site grátis.")
    assert any("confirme para aplicar" in c for c in turn.changes)
    conv = chats.board.require(conv.id)
    (edit,) = conv.draft.doc_edits
    assert edit.status == "pending" and "Google Play" in edit.sections[0]["before"]
    path = company_dir(ctx.factory.paths.loompa) / "business.md"
    assert "Google Play" in path.read_text()  # nothing written before Aplicar
    conv = await chats.apply_doc_edit(conv.id, edit.id)
    (edit,) = conv.draft.doc_edits
    text = path.read_text()
    assert edit.status == "applied" and edit.version == 1 and text.startswith("_Versão 1 ·")
    assert "Site gratuito (PWA)" in text and "## Custos" in text
    assert edit.decision_id == "PD-001"
    (record,) = pd.decisions(ctx.factory.paths.loompa)
    assert record["title"].startswith("PD-001") and record["status"] == "vigente"
    assert _log(ctx, ".loompa/company/business.md")[0].startswith("docs(empresa): business")
    hits = ctx.memory.search("Site gratuito PWA", top_k=3)
    assert any("business" in h.chunk.doc_id for h in hits)
    (ev,) = [e for e in ctx.store.events_of_type(ctx.slug, "doc.edited")]
    assert ev["payload"]["version"] == 1 and ev["payload"]["decision"] == "PD-001"
    with pytest.raises(Exception, match="já foi aplicada"):
        await chats.apply_doc_edit(conv.id, edit.id)
    await ctx.aclose()


async def test_the_impact_check_proposes_what_else_changes_and_never_old_records(factory):  # noqa: F811
    """The C-107 case: the store cards leave, the tester guide gets a card, the finished spec
    is history and is not even listed."""
    op = {
        "op": "doc_edit",
        "doc": "business",
        "sections": [
            {"heading": "Canais", "after": "- Site gratuito (PWA)."},
            {"heading": "Custos", "after": "- Nenhum custo fixo."},
        ],
        "why": "sem loja",
    }
    seen: list[str] = []

    def proposals(listing_ids: list[str]) -> list[dict[str, Any]]:
        return [
            {"action": "retire", "target": listing_ids[0], "why": "A loja saiu do produto."},
            {
                "action": "docs_card",
                "target": "docs/guia-testador.md",
                "why": "Cita a loja.",
                "text": "Atualizar o guia do testador: sem loja",
            },
            {"action": "retire", "target": "S-999", "why": "inventado"},
        ]

    held: dict[str, str] = {}

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if "## What may depend on it" in messages[-1].content:
            seen.append(messages[-1].content)
            return json.dumps({"proposals": proposals([held["card"]])})
        return _host([op])(model, messages, tools)

    ctx = make_ctx(factory, script)
    _business(ctx)
    po = ProductOwnerAgent(ctx)
    store_card = po.add_item("Publicar na Play Store", "Conta de desenvolvedor e ficha.").story_id
    held["card"] = store_card
    guide = ctx.factory.paths.loompa / "docs" / "guia-testador.md"
    guide.parent.mkdir(parents=True, exist_ok=True)
    guide.write_text("Instale pela Play Store.\n", encoding="utf-8")
    spec = ctx.factory.paths.specs / "S-001" / "spec.md"
    spec.parent.mkdir(parents=True, exist_ok=True)
    spec.write_text("Publicar na Play Store.\n", encoding="utf-8")
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.DOCS)
    await chats.say(conv.id, "Sem loja: vai ser um site grátis.")
    edit_id = chats.board.require(conv.id).draft.doc_edits[0].id
    conv = await chats.apply_doc_edit(conv.id, edit_id)
    assert store_card in seen[0] and "guia-testador.md" in seen[0]
    assert "specs/S-001" not in seen[0]  # a dated record is history
    edit = conv.draft.doc_edits[0]
    assert [(p["action"], p["target"]) for p in edit.impact] == [
        ("retire", store_card),
        ("docs_card", "docs/guia-testador.md"),
    ]  # the invented target is dropped
    conv, done = chats.answer_impact(conv.id, edit_id, edit.impact[0]["id"], accept=True)
    assert "saiu do backlog" in done
    assert ctx.store.get_story(store_card)["stage"] == "CANCELLED"
    conv, done = chats.answer_impact(conv.id, edit_id, edit.impact[1]["id"], accept=True)
    card = conv.draft.doc_edits[0].impact[1]["story_id"]
    assert ctx.store.get_story(card)["state"]["kind"] == "docs"
    await ctx.aclose()


async def test_a_story_in_progress_is_told_a_document_changed_under_it(factory):  # noqa: F811
    ctx = make_ctx(factory)
    _business(ctx)
    sid = seed_story(ctx, "Tela de boas-vindas")
    state = load_state(ctx, sid)
    assert doc_edits.track(ctx, state) == []  # its first stage: the baseline
    path = company_dir(ctx.factory.paths.loompa) / "business.md"
    path.write_text(pd.stamp(BUSINESS, 7, "C-200"), encoding="utf-8")
    assert doc_edits.track(ctx, state) == ["business"]
    (note,) = [n for n in state.founder_notes if "company/business.md" in n]
    assert "from version 0 to 7" in note and "not a failure" in note
    assert doc_edits.track(ctx, state) == []  # told once
    await ctx.aclose()


async def test_the_vault_lists_versions_and_restores_through_an_edit(factory):  # noqa: F811
    op = {
        "op": "doc_edit",
        "doc": "business",
        "sections": [{"heading": "Canais", "after": "- Site gratuito."}],
        "why": "sem loja",
    }
    ctx = make_ctx(factory, _host([op]))
    _business(ctx)
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.DOCS)
    await chats.say(conv.id, "Sem loja.")
    await chats.apply_doc_edit(conv.id, chats.board.require(conv.id).draft.doc_edits[0].id)
    versions = pd.history(ctx.root, ".loompa/company/business.md")
    assert versions and "business" in versions[0]["message"]
    old = pd.at_version(ctx.root, ".loompa/company/business.md", versions[0]["sha"])
    assert old is not None and "Site gratuito" in old
    edits = pd.whole_edit(old, BUSINESS)
    assert [e["heading"] for e in edits] == ["Canais"]
    await ctx.aclose()


async def test_the_documents_chat_files_no_card_for_a_direction_document(factory):  # noqa: F811
    add = {"op": "add", "title": "Atualizar o business.md", "description": "domínio gratuito"}
    ctx = make_ctx(factory, _host([add]))
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.DOCS)
    await chats.say(conv.id, "Atualize o modelo de negócio.")
    res = await chats.commit(conv.id)
    assert res.created == [] and res.skipped == ["Atualizar o business.md"]
    await ctx.aclose()


def test_the_sprint_report_counts_the_document_edits():
    from loompa.sprint_report import documents

    def ev(type_: str, **p: Any) -> dict[str, Any]:
        return {"type": type_, "payload": p}

    events = [
        ev("doc.proposed"),
        ev("doc.proposed"),
        ev("doc.edited", decision="PD-001"),
        ev("doc.impact", proposals=3),
        ev("backlog.triaged", reason_code="direction_doc"),
    ]
    got = documents(events)
    assert got == {"proposed": 2, "applied": 1, "decisions": 1, "impact": 3, "cards_avoided": 1}
