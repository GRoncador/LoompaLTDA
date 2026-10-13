"""`loompa docs`: read, list and search the documents vault (ADR-0050 §1 to §3)."""

from __future__ import annotations

import typer
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.table import Table

from loompa.cli.main import app, resolve_factory
from loompa.vault import Vault

console = Console()
docs_app = typer.Typer(help="Vault de documentos: ler, listar e busca determinística.")
app.add_typer(docs_app, name="docs")


@docs_app.command("folders")
def folders(factory: str | None = typer.Option(None, "--factory", "-f")) -> None:
    """Lista as 8 pastas do vault e a contagem de documentos."""
    f = resolve_factory(factory)
    v = Vault(f)
    table = Table(title="Pastas do Vault", show_header=True)
    table.add_column("Pasta", style="cyan")
    table.add_column("Descrição")
    table.add_column("Documentos", justify="right", style="green")
    for row in v.list_folders():
        table.add_row(row["label"], row["description"], str(row["count"]))
    console.print(table)


@docs_app.command("list")
def list_docs(
    folder: str | None = typer.Option(None, "--folder", help="Filtrar por pasta"),
    factory: str | None = typer.Option(None, "--factory", "-f"),
) -> None:
    """Lista documentos de uma pasta ou de todo o vault."""
    f = resolve_factory(factory)
    v = Vault(f)
    items = v.list_documents(folder=folder)
    if not items:
        console.print("[yellow]Nenhum documento encontrado.[/yellow]")
        return
    table = Table(title=f"Documentos ({len(items)})", show_header=True)
    table.add_column("ID / Caminho", style="cyan")
    table.add_column("Pasta", style="magenta")
    table.add_column("Título")
    table.add_column("Tamanho", justify="right")
    for item in items:
        table.add_row(item["id"], item["folder"], item["title"], f"{item['size']} B")
    console.print(table)


@docs_app.command("read")
def read(
    doc_id: str = typer.Argument(..., help="ID do documento (ex: company/business.md)"),
    factory: str | None = typer.Option(None, "--factory", "-f"),
) -> None:
    """Lê e renderiza um documento em Markdown."""
    f = resolve_factory(factory)
    v = Vault(f)
    try:
        data = v.read_document(doc_id)
    except FileNotFoundError:
        console.print(f"[red]Documento não encontrado:[/red] {doc_id}")
        raise typer.Exit(1) from None
    console.print(Panel(f"[bold]{data['title']}[/bold] ({data['folder']} · {data['id']})"))
    console.print(Markdown(data["text"]))


@docs_app.command("search")
def search(
    query: str = typer.Argument(..., help="Termo ou frase para buscar"),
    mode: str = typer.Option("name", "--mode", "-m", help="name (por nome) | excerpt (por trecho FTS5)"),
    folder: str | None = typer.Option(None, "--folder", help="Filtrar por pasta"),
    factory: str | None = typer.Option(None, "--factory", "-f"),
) -> None:
    """Busca determinística (por nome ou por trecho) sem chamadas a modelos."""
    f = resolve_factory(factory)
    from loompa.cli.ops import build_context

    ctx = build_context(f)
    v = Vault(ctx)
    results = v.search(query, mode=mode, folder=folder)
    if not results:
        console.print("[yellow]Nenhum resultado encontrado.[/yellow]")
        return
    console.print(f"[green]{len(results)} resultado(s) encontrado(s):[/green]")
    for r in results:
        console.print(f"• [cyan]{r['title']}[/cyan] ({r['folder']} · [dim]{r['id']}[/dim])")
        clean_snip = r["snippet"].replace("<mark>", "[bold underline]").replace("</mark>", "[/bold underline]")
        console.print(f"  {clean_snip}\n")


@docs_app.command("chat")
def docs_chat(
    text: list[str] = typer.Argument(None, help="Primeira pergunta ou mensagem (opcional)."),
    factory: str | None = typer.Option(None, "--factory", "-f"),
    dry_run: bool = typer.Option(False, "--dry-run", help="Sem chamadas de IA (simulação)."),
) -> None:
    """Conversa com o Master sobre os documentos da empresa no Vault."""
    from loompa.cli.chat import chat_docs

    chat_docs(text, factory, dry_run)

