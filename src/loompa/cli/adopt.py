"""`loompa adopt`: study, decide and adopt a technology the factory does not know (plan 19,
ADR-0046). The same flow a meeting starts with the `adopt` op."""

from __future__ import annotations

import asyncio

import typer
from rich.console import Console

from loompa.adoption import AREAS, Adopter
from loompa.cli.main import app, resolve_factory
from loompa.cli.ops import build_context

console = Console()
adopt_app = typer.Typer(help="Adotar uma tecnologia: viabilidade, decisão anotada, plano.")
app.add_typer(adopt_app, name="adopt")


@adopt_app.command("start")
def start(
    technology: str = typer.Argument(..., help="o nome, como o fornecedor chama"),
    area: str = typer.Option("other", "--area", help=" | ".join(AREAS)),
    why: str = typer.Option("", "--why", help="por que você quer"),
    factory: str | None = typer.Option(None, "--factory", "-f"),
) -> None:
    """Abre o épico e põe o estudo de viabilidade no backlog."""
    ctx = build_context(resolve_factory(factory))
    from loompa.kickoff import gate_text, needs_kickoff

    if needs_kickoff(ctx):  # a new factory has one door, its opening brainstorm (ADR-0089)
        console.print(f"[yellow]{gate_text(ctx)}[/yellow]")
        ctx.close()
        raise typer.Exit(code=1)
    item = asyncio.run(Adopter(ctx).start(technology, area=area, why=why, where="cli"))
    console.print(f"{item['id']}: estudo de viabilidade {item['viability_story']} no backlog")


@adopt_app.command("list")
def list_(factory: str | None = typer.Option(None, "--factory", "-f")) -> None:
    """As adoções desta fábrica e onde cada uma está."""
    ctx = build_context(resolve_factory(factory))
    for a in Adopter(ctx).all():
        chain = ", ".join(a.get("chain") or [])
        console.print(
            f"{a['id']} {a['technology']} ({AREAS.get(a['area'], a['area'])}): {a['status']}"
            f" · estudo {a['viability_story']}" + (f" · histórias {chain}" if chain else "")
        )
