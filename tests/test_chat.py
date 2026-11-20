"""Conversations through the dashboard API and `loompa chat` (dry-run, no network)."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from typer.testing import CliRunner

from loompa.cli.main import app
from test_dashboard import client  # noqa: F401

BASE = "/api/factories/demo-hq"
runner = CliRunner()


def column(overview: dict, key: str) -> list:
    return next(c for c in overview["columns"] if c["key"] == key)["stories"]


# ------------------------------------------------------------------------------- API


def test_a_sprint_meeting_over_the_api(client: TestClient):
    r = client.post(
        f"{BASE}/conversations", json={"kind": "meeting", "text": "Tela de login; Exportar CSV"}
    )
    assert r.status_code == 200
    body = r.json()
    cid = body["conversation"]["id"]
    assert cid == "C-001" and body["turn"]["reply"] and body["turn"]["changes"] == []
    # nothing in the backlog yet: a new idea, offered to the Product Manager (ADR-0062)
    assert body["conversation"]["draft"]["items"] == []
    assert body["conversation"]["draft"]["pm_offer"] == "Tela de login; Exportar CSV"
    # the PM opened with the product's status, the PO with where the work stands
    pm, po = body["conversation"]["turns"][:2]
    assert pm["name"] == "Product Manager Loompa" and pm["text"].startswith("Status do produto")
    assert po["name"] == "Product Owner Loompa" and "No backlog: 0 cards" in po["text"]

    r = client.post(f"{BASE}/conversations/{cid}/pm", json={})
    ideas = r.json()["conversation"]["draft"]["pm"]["ideas"]
    assert r.status_code == 200 and [i["title"] for i in ideas] == ["Tela de login", "Exportar CSV"]
    r = client.post(f"{BASE}/conversations/{cid}/pm/decide", json={"send": True})
    assert r.status_code == 200 and r.json()["conversation"]["draft"]["pm"] is None
    assert "SF-002 · Exportar CSV" in r.json()["turn"]["reply"]
    r = client.post(f"{BASE}/conversations/{cid}/pm/decide", json={"send": True})
    assert r.status_code == 409  # the PM already left the meeting

    r = client.post(f"{BASE}/conversations/{cid}/messages", json={"text": "SF-001 e SF-002"})
    assert len(r.json()["conversation"]["draft"]["items"]) == 2
    # the cards the Product Owner put in are its proposal, made in that turn (C-122)
    assert r.json()["conversation"]["draft"]["proposal"]["keys"] == ["SF-001", "SF-002"]
    ov = client.get(f"{BASE}/overview").json()  # the sprint lives in the session until saved
    assert ov["sprint"] is None and len(column(ov, "BACKLOG")) == 2
    assert [c["id"] for c in ov["conversations"]] == [cid] and ov["conversations"][0]["cards"] == 2

    r = client.post(
        f"{BASE}/conversations/{cid}/draft",
        json={
            "ops": [
                {"op": "update", "ref": "SF-002", "in_sprint": False},
                {"op": "goal", "text": "Meta"},
            ]
        },
    )
    draft = r.json()["conversation"]["draft"]
    assert r.json()["report"]["changes"] and draft["goal"] == "Meta"
    assert [i["in_sprint"] for i in draft["items"]] == [True, False]

    # asking again still works: the proposal is made over
    r = client.post(f"{BASE}/conversations/{cid}/propose")
    assert r.status_code == 200
    assert r.json()["conversation"]["draft"]["proposal"]["keys"] == ["SF-001", "SF-002"]
    assert r.json()["conversation"]["turns"][-1]["name"] == "Product Owner Loompa"
    # `run` defaults to true, but a panel opened with --no-engine never starts an engine by itself
    # (contas Sprint 2: the sprint ran inside the panel and `loompa run` found the factory busy)
    r = client.post(f"{BASE}/conversations/{cid}/commit", json={"start_sprint": True})
    assert r.status_code == 200
    assert client.get(f"{BASE}/overview").json()["factory"]["engine"] is False
    result = r.json()["result"]
    assert result["existing"] == ["SF-001", "SF-002"] and result["sprint_id"] == "S-001"
    assert r.json()["conversation"]["status"] == "committed"
    ov = client.get(f"{BASE}/overview").json()
    assert ov["sprint"]["id"] == "S-001" and ov["sprint"]["goal"] == "Meta"
    assert ov["sprint"]["story_ids"] == ["SF-001"]  # SF-002 stayed out of the sprint
    assert [s["id"] for s in column(ov, "BACKLOG")] == ["SF-002"] and ov["conversations"] == []

    assert (
        client.post(f"{BASE}/conversations/{cid}/messages", json={"text": "x"}).status_code == 409
    )
    assert client.get(f"{BASE}/conversations/{cid}").json()["conversation"]["result"]["existing"]
    assert client.get(f"{BASE}/conversations?status=open").json() == []
    assert [c["id"] for c in client.get(f"{BASE}/conversations").json()] == [cid]


def test_a_brainstorm_over_the_api_ends_in_the_backlog(client: TestClient):
    r = client.post(
        f"{BASE}/conversations", json={"kind": "brainstorm", "text": "Ideias de onboarding"}
    )
    body = r.json()
    conv = body["conversation"]
    assert conv["kind"] == "brainstorm" and conv["turns"][1]["name"] == "Product Manager Loompa"
    assert {"analyst", "architect", "ux", "product_manager"} <= {
        c["role"] for c in body["consultants"]
    }
    cid = conv["id"]
    r = client.post(f"{BASE}/conversations/{cid}/commit", json={})
    assert r.status_code == 409 and "aprove o rumo" in r.json()["detail"]
    r = client.post(
        f"{BASE}/conversations/{cid}/consult",
        json={"role": "analyst", "question": "Quem faz isso bem?"},
    )
    conv = r.json()["conversation"]
    assert conv["turns"][-1]["name"] == "Analyst Loompa" and conv["limits"]  # no web in dry-run
    assert (
        client.post(
            f"{BASE}/conversations/{cid}/consult", json={"role": "legal", "question": "?"}
        ).status_code
        == 409
    )
    r = client.post(f"{BASE}/conversations/{cid}/approve")
    assert r.status_code == 200 and r.json()["conversation"]["draft"]["split"][0]["key"] == "C1"
    r = client.post(
        f"{BASE}/conversations/{cid}/draft",
        json={"ops": [{"op": "update", "ref": "C1", "priority": 1}], "split": True},
    )
    assert r.json()["conversation"]["draft"]["split"][0]["priority"] == 1
    r = client.post(f"{BASE}/conversations/{cid}/commit", json={})
    assert r.status_code == 200 and r.json()["result"]["created"] == ["SF-001"]
    assert r.json()["conversation"]["status"] == "committed"
    ov = client.get(f"{BASE}/overview").json()
    assert [s["origin"] for s in column(ov, "BACKLOG")] == ["brainstorm"]
    # a brainstorm cannot start a sprint
    other = client.post(f"{BASE}/conversations", json={"kind": "brainstorm", "text": "outra"})
    r = client.post(
        f"{BASE}/conversations/{other.json()['conversation']['id']}/commit",
        json={"start_sprint": True},
    )
    assert r.status_code == 409 and "só uma reunião" in r.json()["detail"]
    reopened = client.post(f"{BASE}/conversations/{other.json()['conversation']['id']}/reopen")
    assert reopened.status_code == 200


def test_conversation_errors_are_plain_http_errors(client: TestClient):
    assert client.get(f"{BASE}/conversations/C-404").status_code == 404
    assert (
        client.post(f"{BASE}/conversations/C-404/messages", json={"text": "oi"}).status_code == 404
    )
    assert client.post(f"{BASE}/conversations", json={"kind": "outra"}).status_code == 422
    cid = client.post(f"{BASE}/conversations", json={"kind": "meeting"}).json()["conversation"][
        "id"
    ]
    assert (
        client.post(f"{BASE}/conversations/{cid}/messages", json={"text": "  "}).status_code == 409
    )
    r = client.post(f"{BASE}/conversations/{cid}/commit", json={})
    assert r.status_code == 409 and "vazio" in r.json()["detail"]
    r = client.post(f"{BASE}/conversations/{cid}/discard")
    assert r.status_code == 200 and r.json()["conversation"]["status"] == "discarded"
    assert client.post(f"{BASE}/conversations/{cid}/discard").status_code == 409


def test_the_morning_meeting_endpoint_keeps_its_shape(client: TestClient):
    r = client.post(f"{BASE}/meeting", json={"goals": "Tela de login; Exportar CSV"})
    assert [s["id"] for s in r.json()["stories"]] == ["SF-001", "SF-002"]
    history = client.get(f"{BASE}/conversations").json()
    assert [(c["id"], c["status"]) for c in history] == [("C-001", "committed")]


# ------------------------------------------------------------------------------- CLI


def init_factory(git_repo: Path, monkeypatch) -> None:
    monkeypatch.chdir(git_repo)
    assert runner.invoke(app, ["init", ".", "--yes", "--name", "Chat"]).exit_code == 0
    opening_done(git_repo)


def opening_done(root: Path) -> None:
    """`init --yes` on a repository with code owes the opening brainstorm (plan 27.3.10, A4):
    these tests start where it is already behind."""
    from loompa.factory import FactoryPaths
    from loompa.kickoff import DONE_KEY
    from loompa.store import Store

    store = Store(FactoryPaths(root).state_db)
    store.set(DONE_KEY, "1")
    store.close()


def test_chat_meeting_starts_a_sprint_from_the_terminal(git_repo: Path, hub, monkeypatch):
    init_factory(git_repo, monkeypatch)
    r = runner.invoke(
        app,
        ["chat", "meeting", "Cadastro de clientes; Relatório mensal", "--dry-run"],
        input="/pm\n/pm-mandar\nSF-001 e SF-002\n/tirar SF-002\n/meta Primeira entrega\n"
        "/rascunho\n/proposta\n/sprint\n",
    )
    assert r.exit_code == 0, r.stdout
    assert "Product Owner Loompa" in r.stdout and "Cadastro de clientes" in r.stdout
    assert "Status do produto" in r.stdout and "No backlog: 0 cards" in r.stdout
    assert "Product Manager Loompa" in r.stdout and "SF-001 · Cadastro de clientes" in r.stdout
    assert "tirei “Relatório mensal” do rascunho (continua no backlog)" in r.stdout
    # the Product Owner's turn that put the cards in was its proposal (C-122); asking again works
    assert "Product Owner Loompa" in r.stdout and "Simulação: mantive o rascunho" in r.stdout
    assert "S-001 iniciado" in r.stdout and "loompa run" in r.stdout
    r = runner.invoke(app, ["sprint", "status"])
    assert "S-001" in r.stdout and "Primeira entrega" in r.stdout and "SF-001" in r.stdout
    assert "SF-002" not in r.stdout  # the dropped card stayed in the backlog
    r = runner.invoke(app, ["chat", "list", "--all"])
    assert "salva" in r.stdout and "C-001" in r.stdout


def test_a_chat_can_be_left_and_resumed(git_repo: Path, hub, monkeypatch):
    init_factory(git_repo, monkeypatch)
    r = runner.invoke(app, ["chat", "meeting", "Login; CSV", "--dry-run"], input="/sair\n")
    assert r.exit_code == 0 and "loompa chat resume C-001" in r.stdout, r.stdout
    r = runner.invoke(app, ["chat", "list"])
    assert "C-001" in r.stdout and "aberta" in r.stdout
    r = runner.invoke(
        app,
        ["chat", "resume", "C-001", "--dry-run"],
        input="/pm\n/pm-mandar\n/incluir SF-001\n/xyz\n/backlog\n",
    )
    assert r.exit_code == 0, r.stdout
    assert "Login" in r.stdout and "Comando desconhecido" in r.stdout
    assert "backlog atualizado (nenhuma nova)" in r.stdout
    r = runner.invoke(app, ["chat", "resume", "C-001", "--dry-run"])
    assert r.exit_code == 1 and "já foi encerrada" in r.stdout
    r = runner.invoke(app, ["chat", "list"])
    assert "Nenhuma conversa em aberto" in r.stdout


def test_ending_the_input_keeps_the_session(git_repo: Path, hub, monkeypatch):
    init_factory(git_repo, monkeypatch)
    r = runner.invoke(app, ["chat", "meeting", "Login", "--dry-run"])  # no more input: Ctrl-D
    assert r.exit_code == 0 and "Conversa guardada" in r.stdout, r.stdout
    assert "C-001" in runner.invoke(app, ["chat", "list"]).stdout


def test_chat_brainstorm_sends_ideas_through_the_product_owner(git_repo: Path, hub, monkeypatch):
    init_factory(git_repo, monkeypatch)
    r = runner.invoke(
        app,
        ["chat", "brainstorm", "Como melhorar o onboarding?", "--dry-run"],
        input="/sprint\n/backlog\n/consultar analyst quem faz isso bem?\n/aprovar\n/backlog\n",
    )
    assert r.exit_code == 0, r.stdout
    assert "Product Manager Loompa" in r.stdout and "Analyst Loompa" in r.stdout
    assert "simulação" in r.stdout  # the missing web is declared
    assert "Comando desconhecido" in r.stdout  # a brainstorm has no /sprint
    assert "aprove o rumo" in r.stdout  # no second OK before the first
    assert "Proposta do Product Owner" in r.stdout
    assert "backlog atualizado (SF-001)" in r.stdout
    r = runner.invoke(app, ["status"])
    assert r.exit_code == 0 and "Kanban" in r.stdout


def test_discarding_saves_nothing(git_repo: Path, hub, monkeypatch):
    init_factory(git_repo, monkeypatch)
    r = runner.invoke(app, ["chat", "meeting", "Login", "--dry-run"], input="/descartar\n")
    assert r.exit_code == 0 and "nada foi salvo" in r.stdout
    assert "Nenhuma conversa" in runner.invoke(app, ["chat", "list"]).stdout
    assert "Nenhum sprint" in runner.invoke(app, ["sprint", "status"]).stdout


def test_a_docs_chat_over_the_api(client: TestClient):
    r = client.post(
        f"{BASE}/conversations", json={"kind": "docs", "text": "Como funciona o modelo de negócio?"}
    )
    assert r.status_code == 200
    body = r.json()
    conv = body["conversation"]
    assert conv["kind"] == "docs"
    assert len(conv["turns"]) >= 1
    assert any("Master Loompa" in t.get("name", "") for t in conv["turns"])

    # Commit with empty draft fails
    cid = conv["id"]
    r = client.post(f"{BASE}/conversations/{cid}/commit", json={})
    assert r.status_code == 409 and "não há sugestões" in r.json()["detail"]

    # Add a draft item to documentation
    r = client.post(
        f"{BASE}/conversations/{cid}/draft",
        json={
            "ops": [
                {
                    "op": "add",
                    "title": "Atualizar seção de público-alvo",
                    "description": "Especificar clientes B2B.",
                }
            ]
        },
    )
    assert r.status_code == 200
    draft = r.json()["conversation"]["draft"]
    assert len(draft["items"]) == 1
    assert draft["items"][0]["kind"] == "docs"

    # Commit sends to PO and files card
    r = client.post(f"{BASE}/conversations/{cid}/commit", json={})
    assert r.status_code == 200
    result = r.json()["result"]
    assert len(result["created"]) == 1
    assert r.json()["conversation"]["status"] == "committed"


def test_chat_docs_cli(git_repo: Path, hub, monkeypatch):
    init_factory(git_repo, monkeypatch)
    # Test loompa chat docs
    r = runner.invoke(
        app,
        ["chat", "docs", "O que diz a constituição?", "--dry-run"],
        input="/rascunho\n/descartar\n",
    )
    assert r.exit_code == 0, r.stdout
    assert "Documentos com o Master Loompa" in r.stdout or "Master Loompa" in r.stdout
    assert "Conversa descartada" in r.stdout

    # Test loompa docs chat
    r = runner.invoke(
        app,
        ["docs", "chat", "--dry-run"],
        input="/sair\n",
    )
    assert r.exit_code == 0, r.stdout
    assert "Conversa guardada" in r.stdout



def test_a_turn_is_printed_once_in_the_terminal(capsys):
    """tamagotchi C-049 (13/10): the Master's briefing came out again after /proposta, a command
    that adds no founder turn."""
    from types import SimpleNamespace as NS

    from loompa.cli.chat import say_aloud
    from loompa.conversations import ConversationKind

    brief = NS(who="master", text="Onde o projeto está", name="Master", changes=[], ignored=[])
    conv = NS(
        id="C-T1", turns=[brief], limits=[], kind=ConversationKind.REVIEW, draft=NS(items=[])
    )
    say_aloud(None, conv)
    conv.turns.append(NS(who="po", text="Proposta de sprint", name="PO", changes=[], ignored=[]))
    say_aloud(None, conv)
    out = capsys.readouterr().out
    assert out.count("Onde o projeto está") == 1 and "Proposta de sprint" in out


def test_a_conversation_meters_its_own_calls(client: TestClient):
    """The meeting window's corner shows what the conversation spent: its calls carry its id,
    the opening's included; another conversation's calls stay out (founder, 28/10)."""
    r = client.post(f"{BASE}/conversations", json={"kind": "brainstorm", "text": "Um app de notas"})
    cid = r.json()["conversation"]["id"]
    opened = client.get(f"{BASE}/conversations/{cid}/cost").json()
    assert opened["calls"] > 0 and opened["cost_usd"] >= 0
    client.post(f"{BASE}/conversations/{cid}/messages", json={"text": "Com etiquetas"})
    assert client.get(f"{BASE}/conversations/{cid}/cost").json()["calls"] > opened["calls"]
    assert client.get(f"{BASE}/conversations/C-999/cost").json() == {"cost_usd": 0, "calls": 0}


def test_a_conversation_streams_its_calls_to_its_window(client: TestClient):
    """The chat window shows the agent thinking as it happens, not "está pensando…": a call with
    no story streams under `conv:<id>` and the finished ones stay for the turn (founder, 28/10)."""
    r = client.post(f"{BASE}/conversations", json={"kind": "brainstorm", "text": "Um app de notas"})
    cid = r.json()["conversation"]["id"]
    live = client.get(f"{BASE}/conversations/{cid}/live").json()
    assert live["call"] is None and live["done"]
    assert all(c["agent"] and "ended" in c for c in live["done"])
    assert client.get(f"{BASE}/conversations/C-999/live").json() == {"call": None, "done": []}


def test_a_brainstorm_reopened_while_an_agent_works_opens_at_once(client: TestClient):
    """Live 20/11: reopening during the first OK's split waited on the lock, window empty."""
    import asyncio

    conv = client.post(f"{BASE}/conversations", json={"kind": "brainstorm", "text": "Ideia"})
    cid = conv.json()["conversation"]["id"]
    rt = client.app.state.hub.get("demo-hq")
    asyncio.run(rt.chat_lock(cid).acquire())  # an agent holds the conversation
    r = client.get(f"{BASE}/conversations/{cid}")
    assert r.json()["proposing"] is True
    rt.chat_lock(cid).release()
    assert client.get(f"{BASE}/conversations/{cid}").json()["proposing"] is False
