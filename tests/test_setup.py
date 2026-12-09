"""`loompa setup` (the onboarding wizard), `loompa doctor` and the services checklist behind them.
No network and no real `claude`/`gh`: probes and binaries are replaced."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import typer
from typer.testing import CliRunner

from conftest import use_openrouter
from loompa.cli.main import app
from loompa.config import Secrets, default_config
from loompa.config.secrets import hub_secrets_path, read_dotenv
from loompa.config.services import collect_services
from loompa.factory import Factory
from loompa.llm import ProbeResult

runner = CliRunner()
GOOD_KEY = "sk-or-good-key-1234567890"
BAD_KEY = "sk-or-bad-key-1234567890"


def openrouter_config():
    config = default_config()
    use_openrouter(config)
    return config


def _only_openrouter(root: Path) -> None:
    """Point the factory's matrix at OpenRouter, so its key is the only one the doctor demands."""
    f = Factory.open(root)
    use_openrouter(f.config)
    f.save()


def by_id(services):
    return {s.id: s for s in services}


# ------------------------------------------------------------------------------ the checklist


def test_checklist_names_what_each_service_is_for_and_what_blocks():
    services = collect_services(
        openrouter_config(), Secrets(), which=lambda name: None, gh_ok=lambda: False
    )
    found = by_id(services)
    assert list(found) == ["openrouter", "tavily", "harness", "github"]
    assert found["openrouter"].blocking and "openrouter.ai/keys" in found["openrouter"].fix
    assert not found["tavily"].blocking and found["tavily"].need == "optional"
    assert not found["harness"].blocking  # the built-in Worker is in use
    assert not found["github"].blocking and "gh auth login" in found["github"].fix
    assert all(s.purpose for s in services)


def test_checklist_is_ready_with_a_key_and_never_carries_its_value():
    key = "sk-or-secret-value-1234567890"
    services = collect_services(
        openrouter_config(),
        Secrets({"OPENROUTER_API_KEY": key}),
        which=lambda name: None,
        gh_ok=lambda: False,
    )
    assert not any(s.blocking for s in services)
    assert key not in repr(services)


def test_the_harness_blocks_only_when_it_is_the_backend_and_is_missing():
    config = openrouter_config()
    secrets = Secrets({"OPENROUTER_API_KEY": GOOD_KEY})
    kwargs = {"gh_ok": lambda: True}
    assert not by_id(collect_services(config, secrets, which=lambda n: None, **kwargs))[
        "harness"
    ].blocking
    config.worker.backend = "harness"
    missing = by_id(collect_services(config, secrets, which=lambda n: None, **kwargs))["harness"]
    assert missing.blocking and "loompa harness setup" in missing.fix
    present = by_id(collect_services(config, secrets, which=lambda n: "/bin/claude", **kwargs))
    assert present["harness"].ok and not present["harness"].blocking


def test_a_factory_saved_with_the_retired_opencode_backend_runs_the_builtin_worker():
    from loompa.config.schema import WorkerConfig

    assert WorkerConfig.model_validate({"backend": "opencode", "opencode_bin": "x"}).backend == "aci"


def test_coderabbit_and_extra_mcp_servers_appear_only_when_configured():
    config = openrouter_config()
    assert "coderabbit" not in by_id(collect_services(config, Secrets(), gh_ok=lambda: True))
    config.quality.coderabbit.enabled = True
    assert "coderabbit" in by_id(
        collect_services(config, Secrets(), which=lambda n: None, gh_ok=lambda: True)
    )
    config.quality.coderabbit.mode = "webhook"
    services = by_id(collect_services(config, Secrets(), gh_ok=lambda: True))
    assert "coderabbit" not in services  # no CLI needed in webhook mode…
    hook = services["coderabbit_webhook"]  # …but the signing secret is
    assert not hook.ok and hook.key_env == "GITHUB_WEBHOOK_SECRET"
    signed = Secrets({"GITHUB_WEBHOOK_SECRET": "x" * 24}, {"GITHUB_WEBHOOK_SECRET": "hub"})
    assert by_id(collect_services(config, signed, gh_ok=lambda: True))["coderabbit_webhook"].ok


# --------------------------------------------------------------------------------- the wizard


@pytest.fixture
def probes(monkeypatch: pytest.MonkeyPatch):
    """Connection tests answer from a list (`True` = ok); binaries and GitHub are absent."""
    answers: list[bool] = []
    asked: list[str] = []

    async def fake_probe(f, names):
        asked.extend(names)
        return [
            ProbeResult(n, ok, "tudo certo" if ok else "chave recusada pelo provedor")
            for n in names
            for ok in [answers.pop(0) if answers else True]
        ]

    monkeypatch.setattr("loompa.cli.providers._probe_all", fake_probe)
    monkeypatch.setattr("loompa.cli.setup._probe_all", fake_probe)
    monkeypatch.setattr("loompa.cli.setup.gh_logged_in", lambda: False)
    monkeypatch.setattr("loompa.config.services.gh_logged_in", lambda which=None: False)
    monkeypatch.setattr(shutil, "which", lambda name, *a, **k: None)
    launched: list[str] = []
    monkeypatch.setattr(typer, "launch", lambda url, **k: launched.append(url) or 0)
    return type("Probes", (), {"answers": answers, "asked": asked, "launched": launched})


@pytest.fixture
def demo(hub, brownfield_repo: Path, monkeypatch) -> Path:
    # these tests are about keys; the product's tools have their own test (test_opening), and
    # this test PATH has no `uv`
    monkeypatch.setattr("loompa.cli.setup.product_tools", lambda f: [])
    assert (
        runner.invoke(app, ["init", str(brownfield_repo), "--yes", "--name", "Demo"]).exit_code == 0
    )
    return brownfield_repo


def test_wizard_takes_the_key_tests_it_and_reports_what_is_left(demo: Path, probes, monkeypatch):
    monkeypatch.setattr("loompa.cli.setup.shutil.which", lambda name: None)
    # the mode: 2, harness (Claude Code not installed: stays on keys); the list: Enter takes the
    # recommended OpenRouter; open the page? no; the key
    result = runner.invoke(
        app,
        ["setup", "--factory", "demo"],
        input=f"2\n\nn\n{GOOD_KEY}\n\n",
    )
    out = result.stdout
    assert result.exit_code == 0, out
    for step in ("Passo 1/3", "Passo 2/3", "Passo 3/3"):
        assert step in out
    assert probes.asked == ["openrouter"]  # tested right after it was typed
    assert read_dotenv(hub_secrets_path())["OPENROUTER_API_KEY"] == GOOD_KEY
    assert GOOD_KEY not in out  # the prompt is hidden and nothing echoes the value
    assert "não achei o comando `claude`" in out  # 2 chosen, but not installed: told so
    assert Factory.open(demo).config.worker.backend == "aci"  # and it stays on API keys
    assert not Factory.open(demo).config.harness.enabled
    assert "Tudo o que é obrigatório está pronto" in out


def test_wizard_offers_to_open_the_page_where_the_key_is_created(demo: Path, probes):
    result = runner.invoke(
        app,
        ["setup", "--factory", "demo"],
        input=f"1\n\ny\n{GOOD_KEY}\n\n",
    )
    assert result.exit_code == 0, result.stdout
    assert probes.launched == ["https://openrouter.ai/keys"]


def test_a_rejected_key_is_wiped_and_asked_again(demo: Path, probes):
    probes.answers.extend([False, True])
    result = runner.invoke(
        app,
        ["setup", "--factory", "demo"],
        input=f"1\n\nn\n{BAD_KEY}\n{GOOD_KEY}\n\n",
    )
    assert result.exit_code == 0, result.stdout
    said = " ".join(result.stdout.split())  # the terminal wraps lines
    assert "recusada" in said and "tente de novo" in said
    assert read_dotenv(hub_secrets_path())["OPENROUTER_API_KEY"] == GOOD_KEY
    assert BAD_KEY not in result.stdout and GOOD_KEY not in result.stdout


def test_skipping_a_key_leaves_it_missing_and_says_how_to_finish(demo: Path, probes):
    result = runner.invoke(app, ["setup", "--factory", "demo"], input="1\n\nn\n\n\n")
    assert result.exit_code == 0, result.stdout
    assert "OPENROUTER_API_KEY" not in read_dotenv(hub_secrets_path())
    assert "Falta:" in result.stdout and "loompa setup" in result.stdout


def test_the_wizard_keeps_a_key_that_is_already_there(demo: Path, probes):
    hub_secrets_path().parent.mkdir(parents=True, exist_ok=True)
    hub_secrets_path().write_text(f"OPENROUTER_API_KEY={GOOD_KEY}\n")
    result = runner.invoke(app, ["setup", "--factory", "demo"], input="1\n\n\n")
    assert result.exit_code == 0, result.stdout
    assert "✔ configurada" in result.stdout and probes.asked == []  # nothing marked by default


def test_the_keys_are_picked_from_one_list_then_asked_one_by_one(demo: Path, probes):
    """09/12, founder's request: one list to mark, then only the marked keys, in order."""
    hub_secrets_path().parent.mkdir(parents=True, exist_ok=True)
    hub_secrets_path().write_text(f"OPENROUTER_API_KEY={GOOD_KEY}\n")
    f = Factory.open(demo)
    from loompa.cli.providers import key_choices

    rows = key_choices(f)
    number = {r["name"]: i for i, r in enumerate(rows, 1)}
    assert rows[-1]["name"] == "tavily"  # web search in the same list
    other = "TAVILY-" + "z" * 20
    new_or = "sk-or-v1-" + "b" * 40
    picks = f"{number['openrouter']}, {number['tavily']}"
    # an unknown number is asked again; OpenRouter (already there) replaced; Tavily: 2 = paste a
    # key instead of signing in, no page, the key
    result = runner.invoke(
        app,
        ["setup", "--factory", "demo"],
        input=f"1\n99\n{picks}\n{new_or}\n2\nn\n{other}\n\n",
    )
    assert result.exit_code == 0, result.stdout
    assert "números de 1 a" in result.stdout
    saved = read_dotenv(hub_secrets_path())
    assert saved["OPENROUTER_API_KEY"] == new_or and saved["TAVILY_API_KEY"] == other
    assert probes.asked == ["openrouter", "tavily"]


# ----------------------------------------------------------------------------------- doctor


def test_doctor_fails_on_a_missing_key_and_passes_once_it_works(demo: Path, probes):
    _only_openrouter(demo)
    missing = runner.invoke(app, ["doctor", "--factory", "demo"])
    assert missing.exit_code == 1 and "loompa setup" in missing.stdout
    hub_secrets_path().parent.mkdir(parents=True, exist_ok=True)
    hub_secrets_path().write_text(f"OPENROUTER_API_KEY={GOOD_KEY}\n")
    ok = runner.invoke(app, ["doctor", "--factory", "demo"])
    assert ok.exit_code == 0 and "Tudo certo" in ok.stdout and probes.asked == ["openrouter"]
    assert GOOD_KEY not in ok.stdout


def test_doctor_fails_when_the_provider_refuses_the_key(demo: Path, probes):
    _only_openrouter(demo)
    hub_secrets_path().parent.mkdir(parents=True, exist_ok=True)
    hub_secrets_path().write_text(f"OPENROUTER_API_KEY={BAD_KEY}\n")
    probes.answers.append(False)
    refused = runner.invoke(app, ["doctor", "--factory", "demo"])
    assert refused.exit_code == 1 and "recusada" in refused.stdout
    assert runner.invoke(app, ["doctor", "--factory", "demo", "--no-test"]).exit_code == 0



def test_the_harness_mode_makes_the_model_keys_a_reserve():
    from loompa.config.services import harness_covers_all

    config = openrouter_config()
    assert by_id(collect_services(config, Secrets(), which=lambda n: None, gh_ok=lambda: True))["openrouter"].blocking
    config.harness.enabled = True
    config.worker.backend = "harness"
    config.harness.roles = [r for r in config.models.roles if r != "worker"]
    assert harness_covers_all(config)
    key = by_id(collect_services(config, Secrets(), which=lambda n: "/bin/claude", gh_ok=lambda: True))["openrouter"]
    assert not key.blocking and key.need == "optional"
