"""`loompa publish`: where the product is published, its founder steps, staging, upkeep
(plan Phase 18, ADR-0044). Production is never reached from here: only the founder's
acceptance in the inbox promotes a release."""

from __future__ import annotations

import asyncio

import typer
from rich.console import Console
from rich.table import Table

from loompa.cli.main import app, resolve_factory
from loompa.cli.ops import build_context
from loompa.publishing import Publisher, PublishError

console = Console()
publish_app = typer.Typer(help="Publicação: staging, produção por aceite e manutenção.")
app.add_typer(publish_app, name="publish")


def _pub(factory: str | None, dry_run: bool = False) -> Publisher:
    return Publisher(build_context(resolve_factory(factory), dry_run=dry_run))


@publish_app.command("status")
def status(factory: str | None = typer.Option(None, "--factory", "-f")) -> None:
    """Plataforma, passos do fundador, versões e o registro da manutenção."""
    o = _pub(factory).overview()
    console.print(f"plataforma: [bold]{o['label'] or o['platform']}[/bold]")
    if o["story_id"]:
        console.print(f"história de ambiente: {o['story_id']}")
    t = Table(show_header=True)
    t.add_column("passo")
    t.add_column("quem")
    t.add_column("situação")
    for s in o["steps"]:
        mark = (
            "—"
            if s["ok"] is None
            else ("[green]ok[/green]" if s["ok"] else "[yellow]falta[/yellow]")
        )
        t.add_row(s["title"][:70], "fundador" if s["owner"] == "founder" else "fábrica", mark)
    if o["steps"]:
        console.print(t)
    for env in ("staging", "production"):
        r = o.get(env)
        if r:
            console.print(f"{env}: {r['url']} ({r['id'][:16]}, {r['at'][:16]})")
    if o["costs"]:
        c = o["costs"]
        console.print(
            f"hospedagem este mês: US$ {c['usd']:.2f}"
            if c["known"]
            else f"hospedagem: {c['reason']}"
        )
    for row in o["register"][:10]:
        console.print(f"• [{row['severity']}] {row['title']} ({row['count']}x) {row['story_id']}")


@publish_app.command("decide")
def decide(
    platform: str = typer.Argument(..., help="firebase | cloudflare | undecided | local"),
    budget: float | None = typer.Option(None, "--budget", help="Orçamento mensal em US$."),
    factory: str | None = typer.Option(None, "--factory", "-f"),
    dry_run: bool = typer.Option(False, "--dry-run"),
) -> None:
    """Decide onde publicar (como na reunião): abre a história de ambiente e os passos."""
    try:
        asyncio.run(_pub(factory, dry_run).decide(platform, budget=budget, where="cli"))
    except PublishError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from None
    console.print(f"[green]✔[/green] decisão gravada: {platform}")


@publish_app.command("verify")
def verify(
    step: str = typer.Argument(..., help="o passo, como em `loompa publish status`"),
    factory: str | None = typer.Option(None, "--factory", "-f"),
) -> None:
    """Confere um passo do fundador agora (o mesmo botão do cartão)."""
    check = _pub(factory).verify_step(step)
    console.print("[green]ok[/green]" if check.ok else f"[yellow]falta:[/yellow] {check.missing}")


@publish_app.command("value")
def value(
    step: str = typer.Argument(...),
    factory: str | None = typer.Option(None, "--factory", "-f"),
) -> None:
    """Cola o valor de um passo (pedido sem eco): vai direto para o arquivo de segredos."""
    text = typer.prompt("valor", hide_input=True)
    try:
        _pub(factory).save_value(step, text)
    except (PublishError, KeyError) as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from None
    console.print("[green]✔[/green] guardado")


@publish_app.command("staging")
def staging(
    factory: str | None = typer.Option(None, "--factory", "-f"),
    dry_run: bool = typer.Option(False, "--dry-run"),
) -> None:
    """Publica agora a versão de teste da base, se houver merge pendente de publicação."""
    pub = _pub(factory, dry_run)
    if not pub.staging_due():
        sha = pub.ctx.worktrees.git("rev-parse", "HEAD")
        pub.note_merge(sha)
    rec = asyncio.run(pub.deploy_staging())
    if rec is None:
        console.print(
            "[yellow]nada publicado: confira os passos em `loompa publish status`[/yellow]"
        )
        raise typer.Exit(1)
    console.print(f"staging: {rec['url']} · conferência {'ok' if rec['check']['ok'] else 'falhou'}")


@publish_app.command("upkeep")
def upkeep(
    factory: str | None = typer.Option(None, "--factory", "-f"),
    dry_run: bool = typer.Option(False, "--dry-run"),
) -> None:
    """Roda a manutenção agora (logs, status, conta do servidor)."""
    found = asyncio.run(_pub(factory, dry_run).upkeep(reason="manual"))
    console.print(f"{len(found)} achado(s)")
