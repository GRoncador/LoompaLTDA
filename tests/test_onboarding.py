import os
import subprocess
from pathlib import Path

import pytest

from loompa.factory import bootstrap_factory
from loompa.onboarding import (
    BrownfieldScanner,
    GreenfieldInitializer,
    detect_mode,
    executive_onboarding_summary,
)


def test_detect_mode(tmp_path: Path, git_repo: Path):
    empty = tmp_path / "empty"
    empty.mkdir()
    assert detect_mode(empty) == "greenfield"
    (empty / "README.md").write_text("# hi")
    assert detect_mode(empty) == "greenfield"  # a README alone is not a project
    (empty / "main.py").write_text("print(1)")
    assert detect_mode(empty) == "brownfield"
    assert detect_mode(git_repo) == "brownfield"
    assert detect_mode(tmp_path / "missing") == "greenfield"


def test_brownfield_scanner_detects_stack(brownfield_repo: Path):
    audit = BrownfieldScanner(brownfield_repo).scan()
    assert audit.primary_language == "Python"
    assert "FastAPI" in audit.stack.frameworks and "SQLAlchemy" in audit.stack.frameworks
    assert "PostgreSQL" in audit.stack.databases
    assert "pytest" in audit.stack.test_frameworks
    assert {"ruff", "mypy"} <= set(audit.stack.linters)
    assert audit.stack.package_managers == ["uv"]
    assert audit.suggested_commands["test"] == "uv run pytest -q"
    assert audit.suggested_commands["lint"] == "uv run ruff check ."
    assert audit.suggested_commands["typecheck"] == "uv run mypy ."
    assert audit.test_file_count == 1 and audit.test_dirs == ["tests"]
    assert audit.ci_files and "GitHub Actions" in audit.stack.ci
    assert audit.docker == ["Dockerfile"]
    assert any("alembic" in m for m in audit.migrations)
    assert any("models.py" in s for s in audit.schemas)
    assert audit.git.is_repo and audit.git.commits == 2 and audit.git.default_branch == "main"
    summary = executive_onboarding_summary(audit, "Demo")
    assert "Relatório de Onboarding" in summary and "FastAPI" in summary


def test_scanner_handles_package_json(tmp_path: Path):
    (tmp_path / "package.json").write_text(
        '{"scripts": {"test": "vitest run", "lint": "eslint ."}, "dependencies": {"react": "18"}, "devDependencies": {"vitest": "2", "typescript": "5", "eslint": "9"}}'
    )
    (tmp_path / "pnpm-lock.yaml").write_text("")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "App.test.tsx").write_text("")
    audit = BrownfieldScanner(tmp_path).scan()
    assert "React" in audit.stack.frameworks and "Vitest" in audit.stack.test_frameworks
    assert audit.suggested_commands == {
        "test": "pnpm run test",
        "lint": "pnpm run lint",
        "typecheck": "npx tsc --noEmit",
    }
    assert audit.test_file_count == 1


def test_greenfield_initializer_writes_skeleton(tmp_path: Path):
    init = GreenfieldInitializer(
        tmp_path, name="Bolos", slug="bolos", preset="python-fastapi", mission="vender bolos"
    )
    assert init.ensure_git() is True
    assert init.ensure_git() is False
    files = init.write_skeleton()
    assert (tmp_path / "src" / "bolos" / "main.py").is_file()
    assert (tmp_path / "tests" / "test_health.py").read_text().startswith("from fastapi.testclient")
    assert len(files) == 6  # with the run contract (plan 27.3.5, G3)
    assert (tmp_path / "loompa.run.yaml").is_file()
    assert init.write_skeleton() == []  # idempotent
    assert "FastAPI" in init.constitution() and "vender bolos" in init.constitution()


def test_bootstrap_greenfield_creates_loompa_dir_and_registers(tmp_path: Path, hub):
    root = tmp_path / "novo"
    result = bootstrap_factory(
        root, name="Novo Produto", preset="python-cli", mission="m", store=hub
    )
    assert result.mode == "greenfield" and result.created_git
    p = result.factory.paths
    assert (
        p.config.is_file()
        and p.constitution.is_file()
        and p.learnings.is_file()
        and p.onboarding_report.is_file()
    )
    assert result.factory.config.quality.test_command == "uv run pytest -q"
    assert result.factory.config.stack.frameworks == ["Typer"]
    assert hub.load().get("novo-produto").path == root.resolve()
    assert ".loompa/worktrees/" in (root / ".gitignore").read_text()
    # story worktrees branch from HEAD, so `init` leaves the new repo with a first commit
    assert result.initial_commit
    tracked = subprocess.run(
        ["git", "ls-files"], cwd=root, capture_output=True, text=True, check=True
    ).stdout.split()
    assert "pyproject.toml" in tracked and ".loompa/config.yaml" in tracked
    assert not any(t.endswith(".db") or t.endswith(".env") for t in tracked)


def test_bootstrap_brownfield_uses_audit(brownfield_repo: Path, hub):
    (brownfield_repo / ".gitignore").write_text("*.pyc\n")
    result = bootstrap_factory(brownfield_repo, store=hub)
    assert result.mode == "brownfield" and result.audit is not None and not result.created_git
    cfg = result.factory.config
    assert cfg.quality.test_command == "uv run pytest -q"
    assert "FastAPI" in cfg.stack.frameworks
    assert "- fastapi" in result.factory.constitution_text()
    assert result.factory.paths.audit_json.is_file()
    gi = (brownfield_repo / ".gitignore").read_text()
    assert gi.startswith("*.pyc") and ".loompa/worktrees/" in gi
    # re-running on a factory continues it (09/12): nothing scanned or rewritten; the line's
    # start brings an older factory's files up to date (scheduler, plan 20.1)
    result.factory.paths.constitution.write_text("# edited\n")
    again = bootstrap_factory(brownfield_repo, store=hub)
    assert again.reattached and again.audit is None
    assert result.factory.constitution_text() == "# edited\n"


@pytest.mark.parametrize("preset", ["python-cli", "python-fastapi"])
def test_a_python_skeleton_passes_its_own_test(tmp_path: Path, preset: str):
    """The skeleton is the base every story branches from: a red baseline on day one makes the
    factory file "pre-existing failures" before anything was built. Two bugs did exactly that:
    no build system (so `uv run` never installed `src/`) and a one-command Typer app (where
    `hello` became the root command)."""
    import sys
    import tomllib

    root = tmp_path / "novo"
    root.mkdir()
    GreenfieldInitializer(
        root, name="Novo Produto", slug="novo-produto", preset=preset
    ).write_skeleton()
    meta = tomllib.loads((root / "pyproject.toml").read_text())
    assert meta["build-system"]["build-backend"] == "hatchling.build"
    assert meta["tool"]["hatch"]["build"]["targets"]["wheel"]["packages"] == ["src/novo_produto"]
    res = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests"],
        cwd=root,
        env={**os.environ, "PYTHONPATH": str(root / "src")},
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert res.returncode == 0, res.stdout[-1500:]
    # ruff's default B008 flags `Path = typer.Option(...)`; the skeleton declares the framework's
    # parameter factories immutable, or every such parameter fails the lint gate.
    immutable = meta["tool"]["ruff"]["lint"]["flake8-bugbear"]["extend-immutable-calls"]
    assert ("typer.Option" if preset == "python-cli" else "fastapi.Depends") in immutable


def test_every_preset_writes_a_run_contract_and_node_react_is_whole(tmp_path: Path):
    """Plan 27.3.5 (G2, G3): node-react had only package.json and App.tsx, and no preset wrote
    `loompa.run.yaml`. The node skeleton was checked by hand on 06/11 (npm install, test, lint,
    tsc and build green); here, that every file it needs is there and every contract parses."""
    from loompa import run_contract
    from loompa.onboarding.greenfield import STACK_PRESETS

    for key in STACK_PRESETS:
        if key == "custom":
            continue
        root = tmp_path / key
        GreenfieldInitializer(root, name="Loja", slug="loja", preset=key).write_skeleton()
        contract = run_contract.load(root)
        assert contract is not None and contract.install
    node = tmp_path / "node-react"
    for rel in ("index.html", "src/main.tsx", "vite.config.ts", "tsconfig.json",
                "eslint.config.js", "src/title.test.ts"):
        assert (node / rel).is_file(), rel
    assert run_contract.load(node).opens
    assert "Tailwind" not in STACK_PRESETS["node-react"].label  # it was promised, never set up


@pytest.mark.parametrize("preset", ["python-fastapi", "python-cli", "node-react"])
def test_every_preset_writes_a_run_contract_that_loads(tmp_path: Path, preset: str):
    """Plan 27.3.5 (G3): the Inspector refuses a product with screens and no contract."""
    from loompa import run_contract

    GreenfieldInitializer(tmp_path, name="Bolos", slug="bolos", preset=preset).write_skeleton()
    contract = run_contract.load(tmp_path)
    assert contract is not None and contract.install
    assert contract.opens == (preset == "node-react")


def test_the_node_react_skeleton_has_what_its_commands_need(tmp_path: Path):
    """Plan 27.3.5 (G2): it was package.json, App.tsx and a README, and every command failed.
    Run for real on 06/11 (npm install, test, lint, tsc, build); here, what each one reads."""
    import json

    GreenfieldInitializer(tmp_path, name="Bolos", slug="bolos", preset="node-react").write_skeleton()
    for rel in (
        "index.html",
        "src/main.tsx",
        "src/App.tsx",
        "vite.config.ts",
        "tsconfig.json",
        "eslint.config.js",
        "src/title.test.ts",
    ):
        assert (tmp_path / rel).is_file(), rel
    pkg = json.loads((tmp_path / "package.json").read_text())
    assert pkg["name"] == "bolos" and {"test", "lint", "dev"} <= set(pkg["scripts"])
    assert {"vitest", "eslint", "typescript-eslint", "@types/react"} <= set(pkg["devDependencies"])
    assert '"Bolos"' in (tmp_path / "src" / "title.ts").read_text()


def test_a_new_factory_takes_its_models_from_a_reference_factory(tmp_path: Path, hub):
    """Plan 27.3.6 (A1): the models, tiers and providers another factory calibrated live,
    instead of the defaults; keys stay where they are."""
    from loompa.config.store import load_config, save_config

    ref_root = tmp_path / "ref"
    bootstrap_factory(ref_root, name="Ref", store=hub, force_mode="greenfield")
    cfg = load_config(ref_root)
    tier = next(iter(cfg.models.tiers))
    cfg.models.tiers[tier][0].model = "vendor/calibrated-model"
    cfg.pricing["vendor/calibrated-model"] = cfg.price_for("x").model_copy(update={"input": 0.42})
    save_config(ref_root, cfg)

    new = bootstrap_factory(
        tmp_path / "nova", name="Nova", store=hub, force_mode="greenfield", models_from="ref"
    ).factory.config
    assert new.models.tiers[tier][0].model == "vendor/calibrated-model"
    assert new.pricing["vendor/calibrated-model"].input == 0.42
    assert new.factory.name == "Nova"  # only the models came across
    plain = bootstrap_factory(tmp_path / "outra", name="Outra", store=hub, force_mode="greenfield")
    assert plain.factory.config.models.tiers[tier][0].model != "vendor/calibrated-model"
    with pytest.raises(ValueError, match="referência"):
        bootstrap_factory(tmp_path / "x", name="X", store=hub, models_from="nao-existe")
