"""`loompa install`: the machine's first run (09/12). After `uv tool install loompa-core` nothing
else is needed: the first `loompa` command in a terminal runs this once, and it can be run again
any time.

It asks only what has no good default: how the factories reach their models (the founder's
Claude Code session, ADR-0096, or API keys) and, for the API, a key. The projects folder is
`~/Projects` unless the founder chose another; the factories already in it are found and
registered as they were. Each factory keeps its own choices; one using the other mode is only
moved with the founder's yes.
"""

from __future__ import annotations

import shutil
import sys
from datetime import UTC, datetime
from pathlib import Path

import typer
from rich.console import Console

from loompa.cli.main import app
from loompa.config import ConfigStore, default_config, load_config, save_config
from loompa.config.schema import FactoryRef
from loompa.factory import Factory, apply_model_access

console = Console()
STEPS = 5
# commands that never start the first-run wizard: they set up the machine themselves, or only
# print, or are called by a harness session and must answer at once
_NO_FIRST_RUN = {"install", "projects-dir", "harness"}


def _step(out: Console, n: int, title: str) -> None:
    out.print(f"\n[bold cyan]Passo {n}/{STEPS} · {title}[/bold cyan]")


def _uses_harness(root: Path) -> bool:
    config = load_config(root)
    return config.harness.enabled and config.worker.backend == "harness"


def _hub_stand_in(store: ConfigStore) -> Factory:
    """The key steps take a factory for its provider list; at install there may be none yet. The
    shipped config stands in, and every key goes to the hub's secrets (all the factories)."""
    return Factory(root=store.home, config=default_config())


def _factories(store: ConfigStore, out: Console) -> list[FactoryRef]:
    added = {ref.slug for ref in store.discover()}
    registry = store.load()
    refs = [r for r in registry.factories if Path(r.path).is_dir()]
    if not refs:
        out.print(
            "  Nenhuma fábrica ainda. A primeira: [bold]loompa init <nome>[/bold] ou "
            "“Nova fábrica” no painel."
        )
        return []
    out.print(f"  {len(refs)} fábrica(s) no hub:")
    for ref in refs:
        mode = "modo harness" if _uses_harness(Path(ref.path)) else "chaves de API"
        new = " [green](encontrada agora)[/green]" if ref.slug in added else ""
        active = " [dim]· ativa[/dim]" if ref.slug == registry.active else ""
        out.print(f"    [cyan]{ref.name}[/cyan] · {ref.path} · {mode}{new}{active}")
    return refs


def _choose_access(store: ConfigStore, out: Console, *, yes: bool) -> str:
    found = shutil.which("claude")
    current = store.load().model_access
    out.print(
        "  [cyan]1[/cyan]) Modo harness — uma sessão do Claude Code que você abre faz o trabalho, "
        "na cota do seu plano (Pro, Max ou Team). O Loompa nunca abre a sessão nem usa o seu login."
        + ("" if found else " [dim](Claude Code não instalado nesta máquina)[/dim]")
    )
    out.print(
        "  [cyan]2[/cyan]) Chaves de API — os Loompas chamam os modelos pelas chaves que você "
        "cadastrar (OpenRouter, por exemplo), pagando por uso."
    )
    default = "2" if current == "api" or (current is None and not found) else "1"
    choice = default if yes else typer.prompt("Escolha", default=default).strip()
    access = "api" if choice == "2" else "harness"
    if access == "harness" and not found:
        out.print(
            "  [yellow]![/yellow] Instale o Claude Code (https://claude.com/claude-code) e entre "
            "com a conta do seu plano. Até lá, os trabalhos esperam na fila do harness."
        )
    registry = store.load()
    registry.model_access = access  # type: ignore[assignment]
    registry.wonka_harness.enabled = access == "harness"
    store.save(registry)
    out.print(
        "  [green]✔[/green] "
        + ("Modo harness" if access == "harness" else "Chaves de API")
        + " para as fábricas novas (e para o Wonka)."
    )
    return access


def _align_factories(refs: list[FactoryRef], access: str, out: Console, *, yes: bool) -> None:
    """Existing factories keep their own mode; the other ones are moved only on the founder's yes.
    Every factory in the harness mode gets its session files written again (they name this
    install's Python)."""
    want_harness = access == "harness"
    others = [r for r in refs if _uses_harness(Path(r.path)) != want_harness]
    if others:
        names = ", ".join(r.name for r in others)
        label = "o modo harness" if want_harness else "as chaves de API"
        if not yes and typer.confirm(f"  Passar também {names} para {label}?", default=False):
            for ref in others:
                root = Path(ref.path)
                config = load_config(root)
                apply_model_access(config, access)
                save_config(root, config)
            out.print(f"  [green]✔[/green] {names}: {label}.")
        else:
            out.print(f"  {names} continua(m) como estava(m) (Configurações › Modo harness, em cada uma).")
    from loompa.harness import setup as harness_setup

    for ref in refs:
        root = Path(ref.path)
        if _uses_harness(root):
            harness_setup.write(root, ref.slug)
    if any(_uses_harness(Path(r.path)) for r in refs):
        out.print(
            "  Arquivos da sessão do harness gravados em cada fábrica. Para abrir a sessão, use o "
            "comando de Configurações › Modo harness, ou [bold]loompa harness setup[/bold] na pasta dela."
        )


def _keys(store: ConfigStore, access: str, out: Console, *, yes: bool, test: bool) -> None:
    from loompa.cli.providers import setup_providers_interactive

    stand_in = _hub_stand_in(store)
    out.print("[dim]As chaves ficam em ~/.loompa/secrets.env (todas as fábricas), nunca no git.[/dim]")
    if yes:
        out.print("  Pulado (--yes). Rode [bold]loompa install[/bold] ou [bold]loompa setup[/bold] para cadastrar.")
        return
    if access == "harness":
        out.print(
            "  No modo harness as chaves são opcionais: servem de reserva e para gerar imagens."
        )
        if not typer.confirm("  Cadastrar uma chave agora?", default=False):
            return
    setup_providers_interactive(stand_in, scope="hub", out=out, test=test)


def _checks(access: str, out: Console) -> None:
    from loompa.config.services import gh_logged_in

    rows = [
        ("git", bool(shutil.which("git")), "obrigatório: cada história trabalha numa cópia própria"),
        ("Claude Code", bool(shutil.which("claude")), "obrigatório no modo harness"),
        ("Node.js (npm)", bool(shutil.which("npm")), "para produtos web e para o painel em modo dev"),
        ("GitHub (gh)", gh_logged_in(), "opcional: Pull Requests pela fábrica"),
    ]
    for label, ok, why in rows:
        required = label == "git" or (label == "Claude Code" and access == "harness")
        mark = "[green]✔[/green]" if ok else ("[red]✘[/red]" if required else "[dim]○[/dim]")
        out.print(f"  {mark} {label} [dim]— {why}[/dim]")


def run_install(store: ConfigStore, out: Console, *, yes: bool = False, test: bool = True) -> None:
    from loompa.cli.providers import setup_web_search_interactive
    from loompa.cli.setup import setup_delivery_interactive

    out.print(
        "[bold]Loompa LTDA · instalação[/bold]\n"
        "Deixa o Loompa pronto para usar nesta máquina. Dá para rodar de novo quando quiser: "
        "[bold]loompa install[/bold]."
    )
    _step(out, 1, "Pasta das fábricas")
    chosen = store.load().projects_dir
    out.print(
        f"  {store.projects_dir()}"
        + ("" if chosen else " [dim](padrão; outra pasta: loompa projects-dir <pasta>)[/dim]")
    )
    refs = _factories(store, out)
    _step(out, 2, "Como as fábricas usam modelos")
    access = _choose_access(store, out, yes=yes)
    _align_factories(refs, access, out, yes=yes)
    _step(out, 3, "Chaves de modelos")
    _keys(store, access, out, yes=yes, test=test)
    _step(out, 4, "Pesquisa na web (opcional)")
    if yes:
        out.print("  Pulado (--yes).")
    else:
        setup_web_search_interactive(_hub_stand_in(store), scope="hub", out=out, test=test)
    _step(out, 5, "Conferência")
    if not yes:
        setup_delivery_interactive(_hub_stand_in(store), out=out)
    _checks(access, out)
    registry = store.load()
    registry.installed_at = datetime.now(UTC)
    store.save(registry)
    out.print(
        "\n[green]Pronto.[/green] Abra o painel: [bold]loompa dashboard[/bold]"
        + ("" if refs else " — e crie a primeira fábrica em “Nova fábrica”.")
    )


def first_run(command: str | None) -> None:
    """Before the first command on a machine with no hub: the wizard in a terminal; elsewhere
    (a script, a harness session) only the factories in the projects folder are registered."""
    store = ConfigStore()
    if command in _NO_FIRST_RUN or store.registry_path.is_file():
        return
    if sys.stdin.isatty() and sys.stdout.isatty():
        console.print("[bold]Primeira vez do Loompa nesta máquina.[/bold]\n")
        run_install(store, console)
        console.print()
    else:
        store.discover()


@app.command()
def install(
    yes: bool = typer.Option(
        False, "--yes", "-y", help="Não perguntar nada: harness se o Claude Code estiver instalado."
    ),
    projects: str | None = typer.Option(
        None, "--projects-dir", help="Pasta das fábricas (padrão: ~/Projects)."
    ),
    test: bool = typer.Option(True, "--test/--no-test", help="Testa cada chave ao guardar."),
) -> None:
    """Deixa o Loompa pronto nesta máquina: acha as fábricas, escolhe harness ou API, chaves."""
    store = ConfigStore()
    if projects:
        from loompa.factory import typed_path

        try:
            store.set_projects_dir(typed_path(projects))
        except ValueError as exc:
            console.print(f"[red]{exc}[/red]")
            raise typer.Exit(code=2) from None
    run_install(store, console, yes=yes, test=test)
