from pathlib import Path

from typer.testing import CliRunner

from conftest import git
from loompa.cli.main import app

runner = CliRunner()


def test_costs_reports_on_a_new_factory(git_repo: Path, hub, monkeypatch):
    """SP-039's report: `loompa costs` failed on an import since the ranking moved to cost per
    task (dcf2b19) and no test ran the command."""
    monkeypatch.chdir(git_repo)
    assert runner.invoke(app, ["init", ".", "--yes", "--name", "Custos"]).exit_code == 0
    r = runner.invoke(app, ["costs"])
    assert r.exit_code == 0, r.stdout


def test_meeting_run_inbox_dry_run(git_repo: Path, hub, monkeypatch):
    monkeypatch.chdir(git_repo)
    assert runner.invoke(app, ["init", ".", "--yes", "--name", "Ops"]).exit_code == 0
    from test_chat import opening_done

    opening_done(git_repo)
    r = runner.invoke(app, ["meeting", "Cadastro de clientes; Relatório mensal", "--dry-run"])
    assert r.exit_code == 0, r.stdout
    assert "SF-001" in r.stdout and "SF-002" in r.stdout and "loompa sprint start" in r.stdout
    r = runner.invoke(app, ["run", "--dry-run"])  # the backlog waits for a sprint
    assert r.exit_code == 0 and "0 histórias processadas" in r.stdout, r.stdout
    r = runner.invoke(app, ["sprint", "start", "--dry-run", "--goal", "Primeira entrega"])
    assert r.exit_code == 0 and "S-001 iniciado" in r.stdout, r.stdout
    r = runner.invoke(app, ["sprint", "start", "--dry-run"])  # one sprint at a time (ADR-0018)
    assert r.exit_code == 1 and "só um sprint roda por vez" in " ".join(r.stdout.split())
    r = runner.invoke(app, ["run", "--dry-run"])
    assert r.exit_code == 0, r.stdout
    assert "2 histórias processadas" in r.stdout
    r = runner.invoke(app, ["sprint", "status"])
    assert r.exit_code == 0 and "S-001" in r.stdout and "rodando" in r.stdout
    out = " ".join(r.stdout.split())
    assert "aguardando decisão" in out and "Primeira entrega" in out
    r = runner.invoke(app, ["inbox", "list"])
    assert r.exit_code == 0 and "DELIVERY" in r.stdout and "SF-001" in r.stdout
    msg_id = r.stdout.split("DELIVERY · ")[1].split(" ")[0]
    r = runner.invoke(app, ["inbox", "reply", msg_id, "--option", "approve", "--dry-run"])
    assert r.exit_code == 0 and "DONE" in r.stdout
    r = runner.invoke(app, ["status"])
    assert r.exit_code == 0 and "Kanban" in r.stdout
    assert "Entregas para revisar: 1" in r.stdout  # SF-002 is still waiting for a look
    r = runner.invoke(app, ["report"])
    assert r.exit_code == 0 and "Resumo do dia" in r.stdout
    r = runner.invoke(app, ["kaizen"])
    assert r.exit_code == 0
    r = runner.invoke(app, ["memory", "search", "constituição"])
    assert r.exit_code == 0
    assert git("log", "--oneline", cwd=git_repo).count("\n") >= 1


def test_ask_support_agents(git_repo: Path, hub, monkeypatch, tmp_path: Path):
    monkeypatch.chdir(git_repo)
    assert runner.invoke(app, ["init", ".", "--yes", "--name", "Ask"]).exit_code == 0
    out = tmp_path / "policy.md"
    r = runner.invoke(
        app,
        [
            "ask",
            "compliance",
            "política de privacidade para app de finanças",
            "--dry-run",
            "--out",
            str(out),
        ],
    )
    assert r.exit_code == 0, r.stdout
    assert out.read_text().startswith("# compliance:") and "Resposta simulada" in out.read_text()
    r = runner.invoke(app, ["ask", "metrics", "churn mensal", "--dry-run"])
    assert r.exit_code == 0 and "SELECT COUNT" in r.stdout
    assert runner.invoke(app, ["ask", "hacker", "x", "--dry-run"]).exit_code == 1
    r = runner.invoke(app, ["inbox", "list"])
    assert "INFO" in r.stdout and "Compliance Loompa" in r.stdout


def test_the_inbox_shows_the_option_keys_and_a_bare_reply_asks_which(
    git_repo: Path, hub, monkeypatch
):
    """tamagotchi SP-022, finding 37: `inbox list` printed the labels without the keys `-o`
    takes (rich read "[opt1]" as a style), and the founder answered in text."""
    from loompa.comms import FounderMessage, MessageKind, Option
    from loompa.factory import Factory
    from loompa.store import Store

    monkeypatch.chdir(git_repo)
    assert runner.invoke(app, ["init", ".", "--yes", "--name", "Ops"]).exit_code == 0
    f = Factory.open(git_repo)
    store = Store(f.paths.state_db)
    msg = FounderMessage(
        factory=f.slug,
        kind=MessageKind.INFO,
        title="Domínio do jogo",
        context="Qual caminho seguir?",
        options=[Option(key="opt1", label="Comprar agora", recommended=True),
                 Option(key="skip", label="Deixar para depois")],
    )
    store.put_message(msg)
    store.close()
    r = runner.invoke(app, ["inbox", "list"], env={"COLUMNS": "200"})
    assert "[opt1] Comprar agora" in r.stdout and "[skip] Deixar para depois" in r.stdout
    r = runner.invoke(app, ["inbox", "reply", msg.id, "--dry-run"], input="skip\n")
    assert r.exit_code == 0, r.stdout
    assert "Qual opção?" in r.stdout
    store = Store(f.paths.state_db)
    assert store.get_message(msg.id).answer.option_key == "skip"
    store.close()
