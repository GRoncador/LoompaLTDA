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


wonka_app = typer.Typer(help="Wonka, o revisor da própria fábrica (ADR-0074).")
app.add_typer(wonka_app, name="wonka")


@wonka_app.command("model")
def wonka_model(
    models: list[str] = typer.Argument(
        None,
        help="provedor/modelo, em ordem de preferência (ex.: openrouter/anthropic/claude-sonnet-5.5).",
    ),
    clear: bool = typer.Option(
        False, "--clear", help="Volta ao tier 1 de engenharia de cada fábrica."
    ),
) -> None:
    """Mostra ou escolhe os modelos do Wonka, os mesmos para todas as fábricas."""
    from loompa.config.schema import ModelCandidate
    from loompa.config.store import ConfigStore

    store = ConfigStore()
    if clear:
        store.set_wonka_models([])
    elif models:
        picked = []
        for m in models:
            provider, _, model = m.partition("/")
            if not model:
                console.print(f"[red]{m}: use provedor/modelo.[/red]")
                raise typer.Exit(1)
            picked.append(ModelCandidate(provider=provider, model=model))
        store.set_wonka_models(picked)
    current = store.wonka_models()
    if current:
        console.print(
            "Wonka usa: "
            + ", ".join(f"{c.provider}/{c.model}" for c in current)
            + "; depois, o tier 1 de engenharia da fábrica."
        )
    else:
        console.print("Wonka usa o tier 1 de engenharia de cada fábrica.")


@wonka_app.command("budget")
def wonka_budget(
    usd: float | None = typer.Argument(None, help="Quanto o Wonka pode gastar por período (US$)."),
    period: str | None = typer.Option(None, "--period", help="weekly (semana) ou monthly (mês)."),
) -> None:
    """Mostra ou define o saldo do Wonka: um só, para todas as fábricas do hub (ADR-0075)."""
    from loompa.config.store import ConfigStore
    from loompa.factory_health import hub_book
    from loompa.finance.tracker import period_label, period_start_iso

    store = ConfigStore()
    if period is not None and period not in ("weekly", "monthly"):
        console.print("[red]Use --period weekly ou monthly.[/red]")
        raise typer.Exit(1)
    if usd is not None and usd < 0:
        console.print("[red]O saldo não pode ser negativo.[/red]")
        raise typer.Exit(1)
    if usd is not None or period is not None:
        store.set_wonka_budget(usd=usd, period=period)
    budget = store.wonka_budget()
    spent = hub_book().wonka_spent(period_start_iso(budget.period))
    waiting = hub_book().queued()
    console.print(
        f"Saldo do Wonka: {_usd(budget.usd)} por {period_label(budget.period)}, para todas as "
        f"fábricas. Gasto neste período: {_usd(spent)}."
    )
    if waiting:
        console.print(f"{len(waiting)} sintoma(s) recorrente(s) esperando o saldo.")
