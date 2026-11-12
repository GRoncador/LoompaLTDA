"""`loompa factory-health`: the factory's own findings (Fase 8.3 and 8.4).

Findings live in the hub and are about Loompa, not the product: list them, read one with its
evidence, scan a sprint or a period again, mark one resolved with the commit that fixed it, and
export them as `factory-improvements.md` to bring to a Loompa development session.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from loompa.cli.main import app, resolve_factory
from loompa.cli.ops import build_context
from loompa.factory_health import (
    current_rate,
    effect_text,
    export_markdown,
    fix_queue,
    hub_book,
    scan,
    written_note,
)
from loompa.sprints import SprintBoard

console = Console(emoji=False)  # a signature like "trace.guard_ignored:guard" is not an emoji code
health_app = typer.Typer(
    help="Autodiagnóstico da fábrica: achados sobre o próprio Loompa, com evidência.",
    invoke_without_command=True,
)
app.add_typer(health_app, name="factory-health")

SEVERITY = {"high": "[red]alta[/red]", "medium": "[yellow]média[/yellow]", "low": "baixa"}


@health_app.callback()
def health_main(
    ctx: typer.Context,
    all_: bool = typer.Option(False, "--all", "-a", help="Inclui os resolvidos."),
    export: Path | None = typer.Option(
        None,
        "--export",
        help="Escreve os achados abertos neste arquivo (factory-improvements.md).",
    ),
    factory: str | None = typer.Option(None, "--factory", "-f", help="Só os desta fábrica."),
) -> None:
    """Lista os achados abertos (todas as fábricas)."""
    if ctx.invoked_subcommand:
        return
    rows = hub_book().findings(status=None if all_ else "open", factory=factory)
    if export is not None:
        export.write_text(export_markdown(rows), encoding="utf-8")
        console.print(f"[green]✔[/green] {len(rows)} achados em {export}")
        return
    if not rows:
        console.print("Nenhum achado aberto. Rode [bold]loompa factory-health scan[/bold].")
        return
    table = Table(show_header=True)
    for col in ("assinatura", "gravidade", "área", "achado", "visto", "tendência"):
        table.add_column(col)
    for r in rows:
        trend = "".join("●" if t["seen"] else "○" for t in r["trend"])
        state = {
            "open": "",
            "resolved": " [green](resolvido)[/green]",
            "vanished": " [dim](sumiu sem correção)[/dim]",
            "dismissed": " [dim](não era defeito)[/dim]",
        }.get(r["status"], "")
        if r["status"] == "resolved" and effect_text(r):
            state = f" [green](resolvido; caiu {effect_text(r)})[/green]"
        if r.get("cause"):
            state += f" [cyan]→ causa {r['cause']}[/cyan]"
        table.add_row(
            r["signature"],
            SEVERITY.get(r["severity"], r["severity"]),
            r["area"],
            r["title"] + (" [dim](provisório)[/dim]" if r["provisional"] else "") + state,
            ", ".join(r["factories"]),
            trend,
        )
    console.print(table)
    console.print("[dim]● visto na varredura · ○ ausente — o mais recente à direita[/dim]")


@health_app.command("show")
def health_show(signature: str) -> None:
    """Um achado com a evidência e os comandos `loompa trace` que abrem cada uma."""
    row = hub_book().get(signature)
    if row is None:
        console.print(f"[red]Nenhum achado começa com {signature}.[/red]")
        raise typer.Exit(1)
    console.print(f"[bold]{row['title']}[/bold]  ({row['signature']})")
    console.print(
        f"gravidade {SEVERITY.get(row['severity'], row['severity'])} · área {row['area']} · "
        f"{row['status']} · visto em {row['seen_in']}"
        + (" · limiar provisório" if row["provisional"] else "")
    )
    console.print(row["detail"])
    if row.get("impact"):
        console.print("impacto: " + ", ".join(f"{k} {v}" for k, v in row["impact"].items()))
    if row.get("hypothesis"):
        console.print(f"[cyan]hipótese{written_note(row)}:[/cyan] {row['hypothesis']}")
    if row.get("fix"):
        console.print(f"[cyan]correção sugerida (hipótese):[/cyan] {row['fix']}")
    for ev in row.get("evidence") or []:
        cmd = ev.get("command")
        rest = {k: v for k, v in ev.items() if k != "command"}
        console.print(f"  • {json.dumps(rest, ensure_ascii=False)}" + (f"  → {cmd}" if cmd else ""))
    if row.get("resolved_commit"):
        console.print(f"[green]resolvido em {row['resolved_commit']}[/green]")
    elif row["status"] == "vanished":
        console.print(f"[dim]sumiu sem correção em {row['resolved_at'][:10]}[/dim]")


@health_app.command("scan")
def health_scan(
    sprint_id: str | None = typer.Argument(None, help="O sprint (padrão: os últimos 7 dias)."),
    since: str | None = typer.Option(None, "--since", help="Desde esta data (AAAA-MM-DD)."),
    factory: str | None = typer.Option(None, "--factory", "-f"),
    dry_run: bool = typer.Option(False, "--dry-run", help="Sem chamada de IA para as hipóteses."),
) -> None:
    """Procura os sinais de novo, sobre um sprint ou um período, e guarda no hub."""
    f = resolve_factory(factory)
    ctx = build_context(f, dry_run=dry_run)
    try:
        sprint = SprintBoard(ctx.store, f.slug).get(sprint_id) if sprint_id else None
        if sprint_id and sprint is None:
            console.print(f"[red]{sprint_id} não existe.[/red]")
            raise typer.Exit(1)
        result = asyncio.run(scan(ctx, sprint=sprint, since=since))
    finally:
        ctx.close()
    console.print(
        f"{len(result.findings)} achados ({len(result.new)} novos, {len(result.back)} voltaram, "
        f"{len(result.confirmed)} correções confirmadas, {len(result.vanished)} sumiram sem "
        f"correção) entre {result.since[:16]} e "
        f"{result.until[:16]}."
    )
    for fnd in result.findings:
        mark = " [green]novo[/green]" if fnd.signature in result.new else ""
        mark += " [red]voltou[/red]" if fnd.signature in result.back else ""
        # seen after its fix, in too few stories yet to say whether the fix worked
        mark += (
            " [yellow]visto após a correção, poucas histórias ainda[/yellow]"
            if (fnd.signature in result.pending)
            else ""
        )
        console.print(f"  [{fnd.severity}] {fnd.signature}: {fnd.title}{mark}")


@health_app.command("resolve")
def health_resolve(
    signature: str,
    commit: str = typer.Option(..., "--commit", "-c", help="O commit do Loompa que corrigiu."),
) -> None:
    """Marca um achado como resolvido. A próxima varredura sem ele confirma a correção."""
    row = hub_book().get(signature)
    if row is None or not hub_book().resolve(row["signature"], commit):
        console.print(f"[red]Nenhum achado começa com {signature}.[/red]")
        raise typer.Exit(1)
    console.print(f"[green]✔[/green] {row['signature']} resolvido em {commit}")


@health_app.command("next")
def health_next(
    as_json: bool = typer.Option(False, "--json", help="Em JSON, para uma sessão automatizada."),
) -> None:
    """O próximo defeito da fábrica a corrigir, com tudo o que uma sessão precisa (ADR-0075)."""
    queue = fix_queue(hub_book())
    if not queue:
        console.print(
            "Nenhum defeito aberto na fila. Rode [bold]loompa factory-health scan[/bold]."
        )
        return
    row = queue[0]
    if as_json:
        keep = (
            "signature",
            "signal",
            "area",
            "severity",
            "title",
            "detail",
            "hypothesis",
            "fix",
            "evidence",
            "impact",
            "stories",
            "factories",
            "streak",
            "usd",
            "effect",
        )
        out = {k: row.get(k) for k in keep}
        out["symptoms"] = [
            {k: s.get(k) for k in ("signature", "title", "detail", "evidence", "impact")}
            for s in row["symptoms"]
        ]
        out["left_in_queue"] = len(queue) - 1
        console.print_json(json.dumps(out, ensure_ascii=False, default=str))
        return
    kind = "causa (Wonka)" if row["signal"] == "wonka" else "sintoma"
    console.print(f"[bold]{row['title']}[/bold]  ({row['signature']}, {kind})")
    console.print(
        f"gravidade {SEVERITY.get(row['severity'], row['severity'])} · área {row['area']} · "
        f"{row['streak']} varredura(s) seguida(s) · fábricas {', '.join(row['factories'])}"
    )
    console.print(row["detail"])
    if row.get("hypothesis"):
        console.print(f"[cyan]hipótese{written_note(row)}:[/cyan] {row['hypothesis']}")
    if row.get("fix"):
        console.print(f"[cyan]correção sugerida (hipótese):[/cyan] {row['fix']}")
    if row.get("effect"):
        console.print(f"[yellow]uma correção anterior não baixou a taxa ({row['effect']})[/yellow]")
    for sym in row["symptoms"]:
        console.print(f"  sintoma {sym['signature']}: {sym['title']}")
        for ev in (sym.get("evidence") or [])[:4]:
            if ev.get("command"):
                console.print(f"    → {ev['command']}")
    for ev in (row.get("evidence") or [])[:6]:
        rest = {k: v for k, v in ev.items() if k != "command"}
        cmd = ev.get("command")
        console.print(f"  • {json.dumps(rest, ensure_ascii=False)}" + (f"  → {cmd}" if cmd else ""))
    console.print(
        f"\nDepois de corrigir: loompa factory-health resolve {row['signature']} --commit <sha>\n"
        f'Se não for defeito: loompa factory-health dismiss {row["signature"]} --why "..."\n'
        f"[dim]{len(queue) - 1} outro(s) na fila.[/dim]"
    )


@health_app.command("dismiss")
def health_dismiss(
    signature: str,
    why: str = typer.Option(..., "--why", help="Por que não é um defeito (lido no código)."),
) -> None:
    """Marca um achado que não era defeito: mede a precisão do Wonka (ADR-0075)."""
    row = hub_book().get(signature)
    _was_linked = (
        {
            r["signature"]
            for r in hub_book().findings(status="open")
            if r.get("cause") == row["signature"]
        }
        if row is not None
        else set()
    )
    if row is None or not hub_book().dismiss(row["signature"], why):
        console.print(f"[red]Nenhum achado começa com {signature}.[/red]")
        raise typer.Exit(1)
    console.print(f"[green]✔[/green] {row['signature']} marcado como não sendo defeito")
    freed = [
        r["signature"]
        for r in hub_book().findings(status="open")
        if row["signal"] == "wonka" and r["signature"] in _was_linked
    ]
    for sig in freed:
        console.print(
            f"  sintoma solto: {sig} — registre o seu veredito: loompa factory-health judge "
            f'{sig} --verdict normal|unclear|factory --why "..."'
        )


@health_app.command("judge")
def health_judge(
    signature: str,
    verdict: str = typer.Option(..., "--verdict", help="normal, unclear ou factory."),
    why: str = typer.Option(..., "--why", help="O que o código e a evidência mostraram."),
    cause: str = typer.Option("", "--cause", help="A causa no hub que explica (com factory)."),
) -> None:
    """Registra o veredito de uma sessão sobre um sintoma, como o Wonka faria (ADR-0075 §4):
    o Wonka lê o porquê e não refaz a investigação enquanto a taxa não crescer."""
    book = hub_book()
    row = book.get(signature)
    if row is None or row["signal"] == "wonka":
        console.print(f"[red]Nenhum sintoma começa com {signature}.[/red]")
        raise typer.Exit(1)
    if verdict not in ("normal", "unclear", "factory"):
        console.print("[red]O veredito é normal, unclear ou factory.[/red]")
        raise typer.Exit(1)
    target = book.get(cause) if cause else None
    if verdict == "factory" and (target is None or target["signal"] != "wonka"):
        console.print("[red]Um veredito factory nomeia a causa no hub: --cause <assinatura>.[/red]")
        raise typer.Exit(1)
    book.judge(row["signature"], verdict, current_rate(book, row), why)
    if target is not None:
        book.link(row["signature"], target["signature"])
    console.print(f"[green]✔[/green] {row['signature']}: {verdict}")
