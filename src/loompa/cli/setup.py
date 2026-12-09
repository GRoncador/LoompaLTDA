"""`loompa setup` and `loompa doctor`: get every service a factory needs working, without knowing
in advance which ones there are.

`setup` is the onboarding wizard (`loompa init` ends in it) and can be re-run any time: each step
says what the thing is for, shows what is already in place and only asks for what is missing.
`doctor` is the same checklist without questions, for "is it all still working?".
"""

from __future__ import annotations

import asyncio
import shutil
import subprocess

import typer
from rich.console import Console
from rich.table import Table

from loompa.cli.main import app, resolve_factory
from loompa.cli.providers import (
    _probe_all,
    _secrets,
    print_providers,
    setup_providers_interactive,
)
from loompa.config.services import Service, collect_services, gh_logged_in
from loompa.factory import Factory

console = Console()
STEPS = 3


def _step(out: Console, n: int, title: str) -> None:
    out.print(f"\n[bold cyan]Passo {n}/{STEPS} · {title}[/bold cyan]")


def setup_mode_interactive(f: Factory, *, out: Console) -> None:
    """How the factory reaches its models (ADR-0096 §9): the harness mode (a new factory's
    default since 09/12), every role's model calls done by a Claude Code session the founder
    opens, on his plan, or API keys.
    Loompa never opens that session: the wizard writes its files and shows the command."""
    from loompa.harness import setup as harness_setup

    h = f.config.harness
    found = shutil.which("claude")
    out.print(
        "  [cyan]1[/cyan]) Chaves de API — os Loompas chamam os modelos pelas chaves que você cadastrar\n"
        "  [cyan]2[/cyan]) Modo harness — uma sessão do Claude Code que você abre faz o trabalho, "
        "na cota do seu plano"
        + ("" if found else " [dim](Claude Code não instalado nesta máquina)[/dim]")
    )
    on = h.enabled and f.config.worker.backend == "harness"
    choice = typer.prompt("Escolha", default="2" if on else "1").strip()
    if choice == "2" and not found:
        out.print(
            "  [yellow]![/yellow] não achei o comando `claude`. Instale o Claude Code, rode "
            "[bold]loompa setup[/bold] de novo e escolha 2. Por enquanto fica o modo com chaves."
        )
        choice = "1"
    if choice == "2":
        h.enabled = True
        h.plan = "claude_code"
        h.roles = sorted(r for r in f.config.models.roles if r != "worker")
        f.config.worker.backend = "harness"  # type: ignore[assignment]
        f.save()
        folder, command = harness_setup.write(f.root, f.slug)
        out.print(
            "  Modo harness ligado para todos os papéis (ajuste em Configurações › Modo harness).\n"
            f"  Arquivos da sessão em {folder}. Para abrir, no seu terminal:\n    {command}\n"
            "  e, na sessão, digite [bold]/mcp__loompa__run[/bold]. As chaves de API ficam opcionais: "
            "servem para imagens e como reserva."
        )
        return
    if on or h.enabled:
        h.enabled = False
        f.config.worker.backend = "aci"  # type: ignore[assignment]
        f.save()
    out.print("  Modo: [bold]chaves de API[/bold]")


def setup_delivery_interactive(f: Factory, *, out: Console) -> None:
    """GitHub: lets the Deployer open the Pull Request. Optional; without it delivery stays local."""
    out.print("  Deixa o Deployer abrir o Pull Request sozinho quando você aprova uma entrega.")
    if gh_logged_in():
        out.print("  [green]✔[/green] GitHub conectado")
        return
    if not shutil.which("gh"):
        out.print(
            "  Opcional. Para ligar: instale https://cli.github.com e rode "
            "[bold]loompa setup[/bold] de novo."
        )
        return
    if not typer.confirm(
        "  O GitHub não está conectado. Conectar agora (gh auth login)?", default=False
    ):
        out.print("  Tudo bem: a entrega fica só no git local.")
        return
    try:
        subprocess.run(["gh", "auth", "login"], check=False)
    except OSError as exc:
        out.print(f"  [yellow]![/yellow] não consegui abrir o gh: {exc}")
    out.print(
        "  [green]✔[/green] GitHub conectado"
        if gh_logged_in()
        else "  [yellow]![/yellow] ainda não conectado; a entrega fica só no git local."
    )


def print_checklist(
    services: list[Service],
    out: Console,
    probes: dict[str, tuple[bool, str]] | None = None,
) -> None:
    table = Table(title="Serviços", show_lines=False)
    table.add_column("", width=1)
    table.add_column("serviço", style="cyan")
    table.add_column("para quê")
    table.add_column("situação")
    for s in services:
        probe = (probes or {}).get(s.id)
        ok = s.ok and (probe is None or probe[0])
        if ok:
            mark = "[green]✔[/green]"
        else:
            mark = "[red]✘[/red]" if s.need == "required" else "[dim]○[/dim]"
        state = s.detail if probe is None or not s.ok else f"{s.detail} · {probe[1]}"
        if not ok and s.fix:
            state += f"\n[dim]{s.fix}[/dim]"
        optional = "" if s.need == "required" else " [dim](opcional)[/dim]"
        table.add_row(mark, s.label + optional, s.purpose, state)
    out.print(table)


def run_setup(f: Factory, *, scope: str, out: Console, test: bool = True) -> list[Service]:
    """The whole wizard. Returns the final checklist."""
    where = (
        "~/.loompa/secrets.env (valem para todas as fábricas)"
        if scope == "hub"
        else ".loompa/.env desta fábrica"
    )
    out.print(f"[dim]As chaves ficam em {where}, nunca no git nem na configuração.[/dim]")
    _step(out, 1, "Como a fábrica usa modelos")
    setup_mode_interactive(f, out=out)
    _step(out, 2, "Chaves (modelos de IA e pesquisa na web)")
    from loompa.config.services import harness_covers_all

    if harness_covers_all(f.config):
        out.print("  No modo harness as chaves são opcionais: servem de reserva e para gerar imagens.")
    setup_providers_interactive(
        f, scope=scope, out=out, test=test, recommend=not harness_covers_all(f.config)
    )
    _step(out, 3, "Entrega no GitHub")
    setup_delivery_interactive(f, out=out)
    services = collect_services(f.config, _secrets(f))
    out.print()
    print_checklist(services, out)
    missing = [s.label for s in services if s.blocking]
    if missing:
        out.print(
            f"\n[yellow]Falta:[/yellow] {', '.join(missing)}. "
            "Rode [bold]loompa setup[/bold] de novo quando tiver."
        )
    else:
        out.print("\n[green]Tudo o que é obrigatório está pronto.[/green]")
    return services


@app.command()
def setup(
    factory: str | None = typer.Option(None, "--factory", "-f"),
    scope: str = typer.Option("hub", "--scope", help="Onde guardar chaves: hub | factory."),
    test: bool = typer.Option(True, "--test/--no-test", help="Testa cada chave ao guardar."),
) -> None:
    """Assistente: chaves (OpenRouter, Tavily…), OpenCode e GitHub, um passo por vez."""
    f = resolve_factory(factory)
    run_setup(f, scope=scope, out=console, test=test)
    print_providers(f, console)


def _check_trace_export(f: Factory) -> None:
    """The optional OTLP copy of the trace: a warning, never a block (the local trace goes on)."""
    endpoint = f.config.trace.otlp.endpoint.strip()
    if not endpoint:
        return
    import httpx

    try:
        httpx.get(endpoint, timeout=3)
    except httpx.HTTPError:
        console.print(
            f"[yellow]![/yellow] O visor do rastro não responde em {endpoint} "
            "(o rastro local continua; o painel sobe o Phoenix sozinho, ou rode "
            "`uvx --from arize-phoenix phoenix serve`)."
        )
        return
    console.print(f"[green]✓[/green] Rastro também enviado por OTLP para {endpoint}.")


def product_tools(f: Factory) -> list[tuple[str, str, bool]]:
    """The programs the product itself declares (plan 27.3.12, A6): the first word of its run
    contract's install, start and login, of the test, lint and typecheck commands, the publishing
    platform's CLI and, for a product with screens, the browser of the smoke check. Each as
    (program, what needs it, found)."""
    import shlex
    import shutil

    from loompa import run_contract
    from loompa.smoke import find_chrome

    need: dict[str, str] = {}

    def add(argv: list[str], why: str) -> None:
        for part in run_contract._parts(argv):
            if part:
                need.setdefault(part[0], why)

    try:
        contract = run_contract.load(f.root)
    except run_contract.ContractError:
        contract = None
    if contract:
        add(contract.install, "instalar o produto")
        add(contract.start, "abrir o produto")
        add(contract.login, "entrar no produto com a conta de teste")
    q = f.config.quality
    for cmd, why in (
        (q.test_command, "rodar os testes"),
        (q.lint_command, "conferir o estilo"),
        (q.typecheck_command, "conferir os tipos"),
    ):
        try:
            add(shlex.split(cmd or ""), why)
        except ValueError:
            pass
    out = [(prog, why, bool(shutil.which(prog))) for prog, why in need.items()]
    platform = f.config.publish.platform
    cli = {"firebase": "firebase", "cloudflare": "wrangler"}.get(platform)
    if cli:
        found = bool(shutil.which(cli) or shutil.which("npx"))
        out.append((cli, "publicar (ou npx, que o baixa)", found))
    if contract and contract.opens:
        out.append(("navegador Chrome", "conferir as telas", bool(find_chrome())))
    return out


def _check_product_tools(f: Factory) -> list[str]:
    missing = []
    for prog, why, found in product_tools(f):
        if found:
            console.print(f"[green]✓[/green] {prog} (para {why}).")
        else:
            console.print(f"[red]✗[/red] {prog} não está instalado: a fábrica precisa dele para {why}.")
            missing.append(prog)
    return missing


def _check_memory(f: Factory) -> None:
    """The organizational memory's embedder (plan 13.1): every factory ran on hashed n-grams for
    weeks because the real one was never installed, and nothing said so. Never blocking."""
    from loompa.memory import get_embedder

    model = f.config.memory.embedding_model
    with console.status("Carregando o modelo da memória (a primeira vez baixa ~220 MB)…"):
        emb = get_embedder(model)
    if emb.name == model:
        console.print(f"[green]✓[/green] Memória da fábrica: {model}.")
        return
    console.print(
        "[yellow]![/yellow] Memória da fábrica: o modelo de busca por sentido não carregou; "
        "ela segue funcionando, mas compara letras em vez de sentido. "
        "Confira a conexão (o primeiro uso baixa o modelo) e rode [bold]uv tool upgrade "
        "loompa-core[/bold]."
    )
    if getattr(emb, "fallback_reason", ""):
        console.print(f"[dim]  motivo: {emb.fallback_reason}[/dim]")


@app.command()
def doctor(
    factory: str | None = typer.Option(None, "--factory", "-f"),
    test: bool = typer.Option(
        True, "--test/--no-test", help="Faz uma chamada mínima em cada chave."
    ),
) -> None:
    """Confere se tudo o que a fábrica usa está pronto, sem perguntar nada."""
    f = resolve_factory(factory)
    services = collect_services(f.config, _secrets(f))
    probes: dict[str, tuple[bool, str]] = {}
    if test:
        keyed = [s.id for s in services if s.key_env and s.ok]
        if keyed:
            for r in asyncio.run(_probe_all(f, keyed)):
                probes[r.name] = (r.ok, r.detail)
    print_checklist(services, console, probes)
    _check_trace_export(f)
    _check_memory(f)
    tools_missing = _check_product_tools(f)
    failing = [
        s
        for s in services
        if s.blocking or (s.need == "required" and s.id in probes and not probes[s.id][0])
    ]
    if tools_missing and not failing:
        console.print("\nInstale as ferramentas que faltam e rode [bold]loompa doctor[/bold] de novo.")
        raise typer.Exit(code=1)
    if failing:
        console.print("\nCorrija com [bold]loompa setup[/bold].")
        raise typer.Exit(code=1)
    console.print("\n[green]Tudo certo.[/green]")
