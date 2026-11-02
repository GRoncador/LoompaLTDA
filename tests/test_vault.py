from pathlib import Path

import pytest
from starlette.testclient import TestClient

from loompa.company import ensure_templates
from loompa.dashboard.app import create_app
from loompa.engine.context import EngineContext
from loompa.factory import bootstrap_factory
from loompa.vault import FOLDER_KEYS, Vault


def test_vault_folders_and_documents(tmp_path: Path):
    """ADR-0050 §1: The 8 folders are views over what the factory stores."""
    root = tmp_path / "factory"
    f = bootstrap_factory(root, name="Test Factory", preset="custom").factory
    ensure_templates(f.paths.loompa)

    # Add an ADR
    (f.paths.decisions / "ADR-0001-engine.md").write_text(
        "# ADR-0001: The engine\n\nDecision about LangGraph.", encoding="utf-8"
    )

    # Add a spec
    s_dir = f.paths.specs / "S-001"
    s_dir.mkdir(parents=True)
    (s_dir / "spec.md").write_text("# S-001 Spec\n\nCriteria 1.", encoding="utf-8")
    (s_dir / "plan.md").write_text("# S-001 Plan\n\nSteps.", encoding="utf-8")

    # Add a report
    f.paths.reports.mkdir(parents=True, exist_ok=True)
    (f.paths.reports / "SP-001.md").write_text(
        "# Sprint SP-001 Report\n\nDelivered 4 stories.", encoding="utf-8"
    )

    v = Vault(f)
    folders = v.list_folders()
    assert len(folders) == 9  # with the product decisions (ADR-0080)
    keys = [row["key"] for row in folders]
    assert keys == list(FOLDER_KEYS)

    # Check document listing
    docs = v.list_documents()
    doc_ids = [d["id"] for d in docs]
    assert "company/business.md" in doc_ids
    assert "decisions/ADR-0001-engine.md" in doc_ids
    assert "constitution.md" in doc_ids
    assert "specs/S-001/spec.md" in doc_ids
    assert "specs/S-001/plan.md" in doc_ids
    assert "reports/SP-001.md" in doc_ids

    # Filter by folder
    dec_docs = v.list_documents(folder="decisoes")
    assert all(d["folder"] == "decisoes" for d in dec_docs)
    assert any(d["id"] == "decisions/ADR-0001-engine.md" for d in dec_docs)


def test_vault_read_document_and_security(tmp_path: Path):
    """ADR-0050 §2: Reader reads markdown documents; directory traversal rejected."""
    root = tmp_path / "factory"
    f = bootstrap_factory(root, name="Test Factory", preset="custom").factory
    (f.paths.decisions / "ADR-0050-vault.md").write_text(
        "# ADR-0050: Documents Vault\n\nRead-only vault in v1.", encoding="utf-8"
    )

    v = Vault(f)
    doc = v.read_document("decisions/ADR-0050-vault.md")
    assert doc["id"] == "decisions/ADR-0050-vault.md"
    assert doc["folder"] == "decisoes"
    assert doc["title"] == "ADR-0050: Documents Vault"
    assert "Read-only vault in v1." in doc["text"]

    # Traversal attempt
    with pytest.raises(ValueError):
        v.read_document("../outside.md")


def test_vault_link_resolution(tmp_path: Path):
    """ADR-0050 §2: Links between documents resolve to open inside the vault."""
    root = tmp_path / "factory"
    f = bootstrap_factory(root, name="Test Factory", preset="custom").factory
    ensure_templates(f.paths.loompa)
    (f.paths.decisions / "0005-langgraph.md").write_text("# ADR-0005: LangGraph", encoding="utf-8")
    (f.paths.decisions / "0050-vault.md").write_text(
        "# ADR-0050: Vault\n\nLink to [ADR-0005](0005-langgraph.md).", encoding="utf-8"
    )

    v = Vault(f)
    # Relative path from inside decisions/
    resolved = v.resolve_link("decisions/0050-vault.md", "0005-langgraph.md")
    assert resolved == "decisions/0005-langgraph.md"

    # Up one folder to company/
    resolved2 = v.resolve_link("decisions/0050-vault.md", "../company/business.md")
    assert resolved2 == "company/business.md"

    # Stem / ID match
    resolved3 = v.resolve_link("decisions/0050-vault.md", "0005")
    assert resolved3 == "decisions/0005-langgraph.md"


def test_vault_deterministic_search(tmp_path: Path):
    """ADR-0050 §3: Deterministic search by name and by excerpt on FTS5."""
    root = tmp_path / "factory"
    f = bootstrap_factory(root, name="Test Factory", preset="custom").factory
    ctx = EngineContext.build(f, dry_run=True)

    # Write documents
    (f.paths.decisions / "ADR-0050-the-documents-vault.md").write_text(
        "# ADR-0050: The documents vault\n\nBusca determinística sem modelos na fábrica.",
        encoding="utf-8",
    )
    (f.paths.company / "business.md").write_text(
        "# Modelo de negócio\n\nProposta de valor diferenciada para clientes ideais.",
        encoding="utf-8",
    )
    ctx.index_memory()

    v = Vault(ctx)

    # 1. Search by name (case- and accent-insensitive substring)
    name_hits = v.search("vault", mode="name")
    assert any("ADR-0050" in h["title"] for h in name_hits)

    # Accent-insensitive: "negocio" matches "Modelo de negócio"
    name_hits_accent = v.search("negocio", mode="name")
    assert any("Modelo de negócio" in h["title"] for h in name_hits_accent)

    # 2. Search by excerpt (exact phrase on FTS5)
    phrase_hits = v.search("busca determinística", mode="excerpt")
    assert len(phrase_hits) > 0
    assert phrase_hits[0]["id"] == "decisions/ADR-0050-the-documents-vault.md"
    assert "<mark>" in phrase_hits[0]["snippet"]

    # Filtered by folder
    empresa_hits = v.search("valor", mode="name", folder="empresa")
    assert all(h["folder"] == "empresa" for h in empresa_hits)


def test_vault_api_endpoints(hub, tmp_path: Path):
    """REST endpoints under /api/factories/{slug}/vault/..."""
    root = tmp_path / "factory"
    f = bootstrap_factory(root, name="Test Factory", store=hub).factory
    ensure_templates(f.paths.loompa)
    (f.paths.decisions / "ADR-0001.md").write_text("# ADR-0001\n\nConteúdo.", encoding="utf-8")

    app = create_app(dry_run=True, run_engine=False, store=hub)
    client = TestClient(app)

    # Folders
    r = client.get(f"/api/factories/{f.slug}/vault/folders")
    assert r.status_code == 200
    folders = r.json()
    assert len(folders) == 9  # with the product decisions (ADR-0080)

    # Documents
    r = client.get(f"/api/factories/{f.slug}/vault/documents?folder=decisoes")
    assert r.status_code == 200
    docs = r.json()
    assert any(d["id"] == "decisions/ADR-0001.md" for d in docs)

    # Single document
    r = client.get(f"/api/factories/{f.slug}/vault/document?id=decisions/ADR-0001.md")
    assert r.status_code == 200
    doc = r.json()
    assert doc["title"] == "ADR-0001"
    assert "Conteúdo." in doc["text"]

    # Search
    r = client.get(f"/api/factories/{f.slug}/vault/search?q=ADR-0001&mode=name")
    assert r.status_code == 200
    results = r.json()
    assert len(results) > 0

    # Resolve link
    r = client.get(
        f"/api/factories/{f.slug}/vault/resolve-link?current_id=decisions/ADR-0001.md&href=company/business.md"
    )
    assert r.status_code == 200
    assert r.json()["target"] == "company/business.md"


def test_vault_cli_commands(tmp_path: Path, hub):
    """CLI commands under loompa docs ..."""
    from typer.testing import CliRunner

    from loompa.cli.main import app

    runner = CliRunner()
    root = tmp_path / "factory"
    r = runner.invoke(app, ["init", str(root), "--yes", "--name", "Test Fac"])
    assert r.exit_code == 0

    ensure_templates(root / ".loompa")
    (root / ".loompa" / "decisions" / "ADR-0001.md").write_text(
        "# ADR-0001: LangGraph\n\nTexto do ADR.", encoding="utf-8"
    )

    # 1. folders
    res = runner.invoke(app, ["docs", "folders", "-f", "test-fac"])
    assert res.exit_code == 0, res.output
    assert "Empresa" in res.output
    assert "Decisões" in res.output

    # 2. list
    res = runner.invoke(app, ["docs", "list", "-f", "test-fac", "--folder", "decisoes"])
    assert res.exit_code == 0
    assert "ADR-0001" in res.output

    # 3. read
    res = runner.invoke(app, ["docs", "read", "decisions/ADR-0001.md", "-f", "test-fac"])
    assert res.exit_code == 0
    assert "Texto do ADR." in res.output

    # 4. search
    res = runner.invoke(app, ["docs", "search", "LangGraph", "-f", "test-fac", "--mode", "name"])
    assert res.exit_code == 0
    assert "ADR-0001" in res.output
