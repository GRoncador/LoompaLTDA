"""`loompa triage-replay`: the layer-0 triage of founder notes run over a factory's history.

Read-only: it reads the events, the inbox, the traces and git, and says where each stop would
have gone (founder, Architect, Wonka, backlog) and what came after it. Nothing is changed.
"""

from __future__ import annotations

from collections import Counter

import typer
from rich.console import Console
from rich.table import Table

from loompa.cli.main import app, resolve_factory
from loompa.triage import WONKA_CALL_USD, Route, replay

console = Console(emoji=False)

ROUTE_PT = {
    Route.FOUNDER: "fundador",
    Route.ARCHITECT: "Arquiteto",
    Route.WONKA: "Wonka",
    Route.PARK: "backlog",
}


def _usd(v: float) -> str:
    return f"US$ {v:.2f}".replace(".", ",")


@app.command("triage-replay")
def triage_replay(
    factory: str | None = typer.Option(None, "--factory", "-f"),
    since: str = typer.Option("", "--since", help="Desde esta data (AAAA-MM-DD)."),
    every: bool = typer.Option(False, "--all", "-a", help="Lista todas as paradas."),
) -> None:
    """Simula a camada 0 da triagem sobre o histórico: para onde cada parada iria."""
    f = resolve_factory(factory)
    verdicts = replay(f.root, f.slug, since)
    if not verdicts:
        console.print("Nenhuma parada no período.")
        return
    routes = Counter(v.route for v in verdicts)
    wonka = [v for v in verdicts if v.route == Route.WONKA]
    console.print(
        f"[bold]{len(verdicts)} paradas[/bold] de {verdicts[0].note.at[:10]} a "
        f"{verdicts[-1].note.at[:10]}: "
        + ", ".join(f"{ROUTE_PT[r]} {routes[r]}" for r in Route if routes[r])
    )
    console.print(
        f"Wonka: {len(wonka)} leituras ≈ {_usd(len(wonka) * WONKA_CALL_USD)}; "
        f"'Tentar de novo' deixaria de ser recomendado em {sum(v.demote_retry for v in verdicts)}; "
        f"teto do sprint atingido em {sum(v.capped for v in verdicts)}."
    )
    table = Table(show_header=True)
    for col in (
        "quando",
        "história",
        "motivo",
        "opções",
        "vai para",
        "sinais",
        "resposta",
        "depois",
    ):
        table.add_column(col)
    for v in verdicts if every else [v for v in verdicts if v.signals]:
        n = v.note
        table.add_row(
            n.at[5:16].replace("T", " "),
            n.story_id,
            n.reason,
            "modelo" if v.origin == "model" else "código",
            ROUTE_PT[v.route] + (" (teto)" if v.capped else ""),
            " ".join(f"{s.code}{'!' if s.strong else ''}" for s in v.signals),
            (n.answer or "—") + (" ↓" if v.demote_retry else ""),
            f"{n.stops_after} paradas, {_usd(n.spent_after)}",
        )
    console.print(table)
    console.print(
        "[dim]! = sinal forte · ↓ = 'tentar de novo' deixaria de ser a recomendada · depois = "
        "paradas e gasto da história após esta nota[/dim]"
    )
