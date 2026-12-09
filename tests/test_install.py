"""A machine with no hub (09/12: a formatted MacBook, the project folders kept): the factories in
the projects folder are found as they were, `loompa init` on one continues it, and `loompa install`
leaves the machine ready in the harness mode or on API keys."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from conftest import git
from loompa.cli.main import app
from loompa.config import ConfigStore, load_config
from loompa.factory import Factory, bootstrap_factory
from loompa.worktrees import WorktreeManager

runner = CliRunner()


def _factory(projects: Path, folder: str, *, name: str, hub: ConfigStore, git_repo: Path) -> Path:
    """A factory made on the old machine: its folder, with a hub that is then lost."""
    root = projects / folder
    shutil.copytree(git_repo, root, symlinks=True)
    bootstrap_factory(root, name=name, store=hub)
    return root


def _lose_the_hub(hub: ConfigStore) -> None:
    hub.registry_path.unlink()


def test_the_projects_folder_is_home_projects_until_another_is_chosen(tmp_path: Path, hub):
    assert hub.projects_dir() == tmp_path / "Projects"
    hub.set_projects_dir(tmp_path / "Mine")
    assert hub.projects_dir() == (tmp_path / "Mine").resolve()


def test_the_factories_in_the_projects_folder_are_found_under_their_own_slug(
    tmp_path: Path, hub, git_repo: Path
):
    projects = tmp_path / "Projects"
    batucada = _factory(projects, "batucada-app", name="App Batucada", hub=hub, git_repo=git_repo)
    contas = _factory(projects, "contas", name="Contas", hub=hub, git_repo=git_repo)
    (projects / "not-a-factory").mkdir()
    (contas / ".loompa" / "state.db").write_bytes(b"")  # contas worked last, though listed after
    os.utime(batucada / ".loompa" / "config.yaml", (1, 1))
    _lose_the_hub(hub)

    added = hub.discover()
    assert sorted(r.slug for r in added) == ["app-batucada", "contas"]  # the config's, not the folder's
    registry = hub.load()
    assert registry.get("app-batucada").path == batucada.resolve()
    assert registry.active == "contas"
    assert hub.discover() == []  # already there: nothing changes


def test_a_registered_factory_whose_folder_is_gone_follows_it(tmp_path: Path, hub, git_repo: Path):
    projects = tmp_path / "Projects"
    root = _factory(projects, "old-name", name="App", hub=hub, git_repo=git_repo)
    moved = root.rename(projects / "new-name")
    assert [r.path for r in hub.discover()] == [moved.resolve()]


def test_init_on_a_factory_continues_it_without_scanning_or_rewriting(
    tmp_path: Path, hub, git_repo: Path
):
    root = _factory(tmp_path / "Projects", "batucada-app", name="App Batucada", hub=hub, git_repo=git_repo)
    report = root / ".loompa" / "onboarding_report.md"
    report.write_text("o relatório de antes\n")
    config_before = (root / ".loompa" / "config.yaml").read_text()
    _lose_the_hub(hub)

    r = runner.invoke(app, ["init", str(root)])  # no --yes: and still nothing is asked
    assert r.exit_code == 0, r.stdout
    assert "já era uma fábrica" in r.stdout and "app-batucada" in r.stdout
    assert hub.load().get("app-batucada").path == root.resolve()
    assert report.read_text() == "o relatório de antes\n"
    assert (root / ".loompa" / "config.yaml").read_text() == config_before
    # the panel's "Nova fábrica" on the same folder does the same
    result = bootstrap_factory(root, name="Outro Nome", store=hub)
    assert result.reattached and result.factory.config.factory.name == "App Batucada"


def test_init_refuses_a_second_folder_with_a_registered_slug(tmp_path: Path, hub, git_repo: Path):
    first = _factory(tmp_path / "Projects", "a", name="Same", hub=hub, git_repo=git_repo)
    copy = tmp_path / "copy"
    shutil.copytree(first, copy, symlinks=True)
    r = runner.invoke(app, ["init", str(copy)])
    assert r.exit_code == 2 and "Já há uma fábrica 'same'" in r.stdout


def test_a_new_factory_follows_the_mode_chosen_at_install(git_repo: Path, hub):
    registry = hub.load()
    registry.model_access = "api"
    hub.save(registry)
    config = bootstrap_factory(git_repo, name="Nova", store=hub).factory.config
    assert not config.harness.enabled and config.worker.backend == "aci"


def test_a_new_factory_follows_the_harness_mode_chosen_at_install(git_repo: Path, hub):
    registry = hub.load()
    registry.model_access = "harness"
    hub.save(registry)
    config = bootstrap_factory(git_repo, name="Nova", store=hub).factory.config
    assert config.harness.enabled and config.worker.backend == "harness"
    assert "master" in config.harness.roles and "worker" not in config.harness.roles


def test_install_finds_the_factories_and_leaves_the_machine_in_the_harness_mode(
    tmp_path: Path, hub, git_repo: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(shutil, "which", lambda name: f"/usr/bin/{name}")
    projects = tmp_path / "Projects"
    root = _factory(projects, "batucada-app", name="App Batucada", hub=hub, git_repo=git_repo)
    _lose_the_hub(hub)

    r = runner.invoke(app, ["install", "--yes"])
    assert r.exit_code == 0, r.stdout
    assert "App Batucada" in r.stdout and "encontrada agora" in r.stdout
    registry = hub.load()
    assert registry.model_access == "harness" and registry.wonka_harness.enabled
    assert registry.installed_at is not None and registry.active == "app-batucada"
    # with --yes the factory keeps its own mode (the router, in a test): nothing is moved
    assert not load_config(root).harness.enabled


def test_install_moves_an_existing_factory_only_on_the_founders_yes(
    tmp_path: Path, hub, git_repo: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr("loompa.config.services.gh_logged_in", lambda: True)
    root = _factory(tmp_path / "Projects", "contas", name="Contas", hub=hub, git_repo=git_repo)
    _lose_the_hub(hub)
    # harness; move Contas too: yes; no key now; web search: no page, no key
    r = runner.invoke(app, ["install", "--no-test"], input="1\ny\nn\nn\n\n")
    assert r.exit_code == 0, r.stdout
    config = load_config(root)
    assert config.harness.enabled and config.worker.backend == "harness"
    assert (root / ".loompa" / "harness" / "mcp.json").is_file()  # the session's files, written


def test_install_on_api_keys_asks_for_a_key_and_keeps_it_in_the_hub(
    tmp_path: Path, hub, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(shutil, "which", lambda name: None)
    monkeypatch.setattr("loompa.config.services.gh_logged_in", lambda: False)
    key = "sk-or-v1-" + "a" * 40
    # API keys (the default without Claude Code); no page; the key; no other provider; web
    # search: no page, no key
    r = runner.invoke(app, ["install", "--no-test"], input=f"\nn\n{key}\nn\nn\n\n")
    assert r.exit_code == 0, r.stdout
    assert hub.load().model_access == "api" and not hub.load().wonka_harness.enabled
    assert key in (hub.home / "secrets.env").read_text()
    assert "Nova fábrica" in r.stdout  # no factory yet: where the first one is made


def test_the_first_command_outside_a_terminal_only_registers_the_factories(
    tmp_path: Path, hub, git_repo: Path
):
    _factory(tmp_path / "Projects", "contas", name="Contas", hub=hub, git_repo=git_repo)
    _lose_the_hub(hub)
    r = runner.invoke(app, ["factories", "list"])
    assert r.exit_code == 0, r.stdout
    registry = hub.load()
    assert registry.get("contas") is not None and registry.installed_at is None


def test_a_story_whose_worktree_folder_was_lost_gets_it_back_on_its_branch(git_repo: Path):
    """The hub kept the story worktrees: on a formatted machine their folders are gone, while git
    still lists them and refuses their branches (batucada SF-014, SF-019)."""
    manager = WorktreeManager(git_repo)
    wt = manager.create("SF-014", title="Publicar")
    (wt.path / "work.txt").write_text("feito\n")
    git("add", ".", cwd=wt.path)
    git("commit", "-qm", "work", cwd=wt.path)
    shutil.rmtree(wt.path)
    again = manager.create("SF-014", title="Publicar")
    assert again.branch == wt.branch and (again.path / "work.txt").read_text() == "feito\n"


def test_a_bare_loompa_shows_the_commands(hub):
    r = runner.invoke(app, [])
    assert r.exit_code == 0 and "install" in r.stdout and "init" in r.stdout


def test_install_writes_no_registry_entry_for_a_folder_without_a_slug(tmp_path: Path, hub):
    odd = tmp_path / "Projects" / "odd" / ".loompa"
    odd.mkdir(parents=True)
    (odd / "config.yaml").write_text(yaml.safe_dump({"factory": {"slug": ""}}))
    assert hub.discover() == [] and not hub.registry_path.is_file()
    assert Factory  # imported for the fixtures' types
