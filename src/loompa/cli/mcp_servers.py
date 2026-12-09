"""`loompa mcp`: sign in to a remote MCP server with the founder's account (OAuth) instead of a
pasted key (09/12). The login is the hub's: every factory uses it."""

from __future__ import annotations

import asyncio

import typer
from rich.console import Console

from loompa.cli.main import app, resolve_factory
from loompa.config import default_config

console = Console()
mcp_app = typer.Typer(help="Servidores MCP (ferramentas externas, como a busca da Tavily).")
app.add_typer(mcp_app, name="mcp")


def _server_url(name: str) -> str:
    """The server's address in the active factory's config, else in the shipped one."""
    try:
        config = resolve_factory(None).config
    except typer.Exit:
        config = default_config()
    spec = config.tools.servers().get(name) or default_config().tools.servers().get(name)
    if spec is None or spec.transport != "http" or not spec.url:
        console.print(f"[red]Não há servidor MCP remoto chamado '{name}'.[/red]")
        raise typer.Exit(code=2)
    return spec.url


def login_server(name: str, out: Console) -> bool:
    """Sign in in the browser; True when the server answered with the new login."""
    from loompa.mcp.oauth import login

    url = _server_url(name)
    try:
        tools = asyncio.run(login(url, say=out.print))
    except Exception as exc:  # noqa: BLE001 - told plainly; the key stays an option
        out.print(f"  [red]✘[/red] Não consegui entrar: {exc}")
        return False
    out.print(f"  [green]✔[/green] Conectado pela sua conta ({len(tools)} ferramentas disponíveis).")
    return True


@mcp_app.command("login")
def mcp_login(name: str = typer.Argument("tavily", help="Servidor (padrão: tavily).")) -> None:
    """Entra no servidor com a sua conta, pelo navegador, sem colar chave."""
    if not login_server(name, console):
        raise typer.Exit(code=1)


@mcp_app.command("logout")
def mcp_logout(name: str = typer.Argument("tavily")) -> None:
    """Esquece o login do servidor nesta máquina."""
    from loompa.mcp.oauth import logout

    console.print("Login apagado." if logout(_server_url(name)) else "Não havia login guardado.")


@mcp_app.command("status")
def mcp_status() -> None:
    """Mostra como cada servidor MCP remoto se conecta: chave, login ou nenhum."""
    from loompa.config.secrets import Secrets
    from loompa.mcp.oauth import has_login

    try:
        f = resolve_factory(None)
        config, secrets = f.config, Secrets.load(f.root)
    except typer.Exit:
        config, secrets = default_config(), Secrets.load(None)
    for name, spec in config.tools.servers().items():
        if spec.transport != "http":
            continue
        if spec.api_key_env and secrets.get(spec.api_key_env):
            how = "chave"
        elif has_login(spec.url):
            how = "login da conta"
        else:
            how = "nenhum (loompa mcp login " + name + ")"
        console.print(f"  [cyan]{name}[/cyan]: {how}")
