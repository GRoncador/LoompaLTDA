"""`loompa harness`: the founder's harness session doing the factory's sessions (ADR-0096)."""

from __future__ import annotations

import sys

import typer
from rich.console import Console

from loompa.cli.main import app, resolve_factory
from loompa.harness.mcp_server import DEFAULT_URL

console = Console()
harness_app = typer.Typer(help="Sessões feitas pelo harness que você abre (Claude Code).")
app.add_typer(harness_app, name="harness")


@harness_app.command("setup")
def harness_setup(
    factory: str | None = typer.Option(None, "--factory", "-f"),
    url: str = typer.Option(DEFAULT_URL, "--url", help="endereço do painel"),
    parallel: int = typer.Option(2, "--parallel", min=1, max=4),
) -> None:
    """Escreve os arquivos da sessão e mostra o comando para abri-la."""
    from loompa.harness import setup

    f = resolve_factory(factory)
    folder, command = setup.write(f.root, f.slug, url, parallel=parallel)
    console.print(f"[green]✔[/green] arquivos da sessão em {folder}")
    if not f.config.harness.enabled:
        console.print(
            "[yellow]O harness está desligado nesta fábrica:[/yellow] ligue em `harness.enabled` "
            "e escolha os papéis (`harness.roles`, `worker.backend: harness`)."
        )
    console.print("Abra a sessão no seu terminal e digite [bold]/mcp__loompa__run[/bold]:")
    console.print(command, soft_wrap=True)


@harness_app.command("mcp")
def harness_mcp(
    factory: str = typer.Option(..., "--factory", "-f"),
    url: str = typer.Option(DEFAULT_URL, "--url"),
    parallel: int = typer.Option(2, "--parallel", min=1, max=4),
) -> None:
    """O servidor MCP do Loompa (o harness o inicia)."""
    from loompa.harness.mcp_server import serve

    serve(url, factory, parallel=parallel)


@harness_app.command("hook")
def harness_hook(
    factory: str = typer.Option(..., "--factory", "-f"),
    url: str = typer.Option(DEFAULT_URL, "--url"),
) -> None:
    """O gancho de cada ferramenta da sessão (o harness o chama)."""
    from loompa.harness.setup import run_hook

    code, out = run_hook(factory, url, sys.stdin.read())
    if out:
        sys.stdout.write(out)
    raise typer.Exit(code=code)
