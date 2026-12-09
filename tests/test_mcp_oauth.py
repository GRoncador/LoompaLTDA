"""Signing in to a remote MCP server with the founder's account (09/12, Tavily first): the tokens
kept in the hub, the browser's return, the agents using the login when there is no key, and the
keys list offering it. No network: the SDK's flow against the real server was checked by hand."""

from __future__ import annotations

import asyncio
import stat
import time
from pathlib import Path

import pytest
from typer.testing import CliRunner

from loompa.config import default_config
from loompa.config.secrets import Secrets
from loompa.config.services import collect_services
from loompa.mcp import McpHub, oauth
from loompa.mcp.client import _explain, default_connector

URL = "https://mcp.tavily.com/mcp/"
runner = CliRunner()


def _signed_in(expires_in: int = 3600) -> None:
    from mcp.shared.auth import OAuthClientInformationFull, OAuthToken

    storage = oauth.FileTokenStorage(URL)
    asyncio.run(storage.set_client_info(OAuthClientInformationFull(
        client_id="c1", redirect_uris=["http://127.0.0.1:8799/callback"],
    )))  # fmt: skip
    asyncio.run(storage.set_tokens(OAuthToken(
        access_token="at", token_type="Bearer", expires_in=expires_in, refresh_token="rt",
    )))  # fmt: skip


def test_the_login_is_kept_in_the_hub_for_the_owner_only():
    assert not oauth.has_login(URL)
    _signed_in()
    path = oauth.store_path(URL)
    assert path.name == "mcp.tavily.com.json" and path.parent.name == "oauth"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert oauth.has_login(URL)
    assert oauth.logout(URL) and not oauth.has_login(URL)


def test_a_stored_token_past_its_expiry_is_refreshed_not_sent():
    """The SDK knows a token's expiry only for one it received itself: loaded from the file it
    would be sent stale, refused, and an agent run (no browser) would fail instead of refreshing."""
    _signed_in(expires_in=1)
    time.sleep(1.1)
    p = oauth.provider(URL)
    asyncio.run(p._initialize())
    assert not p.context.is_token_valid() and p.context.can_refresh_token()
    _signed_in(expires_in=3600)
    fresh = oauth.provider(URL)
    asyncio.run(fresh._initialize())
    assert fresh.context.is_token_valid()


def test_the_browsers_return_hands_the_code_over(monkeypatch: pytest.MonkeyPatch, unused_port: int):
    monkeypatch.setattr(oauth, "CALLBACK_PORT", unused_port)

    async def run() -> tuple[object, str]:
        cb = oauth._Callback()
        await cb.start()
        try:
            reader, writer = await asyncio.open_connection("127.0.0.1", unused_port)
            writer.write(b"GET /callback?code=abc&state=s1 HTTP/1.1\r\nHost: x\r\n\r\n")
            await writer.drain()
            page = (await reader.read()).decode()
            return await cb.result, page
        finally:
            await cb.close()

    result, page = asyncio.run(run())
    assert result.code == "abc" and result.state == "s1"
    assert "200 OK" in page and "Pode fechar esta aba" in page


def test_a_refused_sign_in_is_said_plainly(monkeypatch: pytest.MonkeyPatch, unused_port: int):
    monkeypatch.setattr(oauth, "CALLBACK_PORT", unused_port)

    async def run() -> BaseException:
        cb = oauth._Callback()
        await cb.start()
        try:
            reader, writer = await asyncio.open_connection("127.0.0.1", unused_port)
            writer.write(b"GET /callback?error=access_denied HTTP/1.1\r\n\r\n")
            await writer.drain()
            await reader.read()
            try:
                await cb.result
            except RuntimeError as exc:
                return exc
            raise AssertionError("a refusal must not look like a code")
        finally:
            await cb.close()

    assert "access_denied" in str(asyncio.run(run()))


@pytest.fixture
def unused_port() -> int:
    import socket

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_with_no_key_the_agents_use_the_login():
    hub = McpHub(default_config(), {})
    spec = hub.config.tools.tavily
    assert "nem login" in hub.unusable(spec)
    _signed_in()
    assert hub.unusable(spec) is None


def test_the_connection_carries_the_login_only_when_there_is_no_key(monkeypatch: pytest.MonkeyPatch):
    from contextlib import AsyncExitStack

    made: list[str] = []
    monkeypatch.setattr(oauth, "provider", lambda url, **k: made.append(url) or None)
    _signed_in()
    spec = default_config().tools.tavily

    async def connect(key: str) -> None:
        async with AsyncExitStack() as stack:
            await default_connector(stack, "tavily", spec, key)

    asyncio.run(connect("tvly-key"))
    assert made == []  # a key wins
    asyncio.run(connect(""))
    assert made == [spec.url]


def test_an_expired_login_tells_the_command_that_renews_it():
    from mcp.client.auth import OAuthFlowError

    said = _explain(BaseExceptionGroup("tg", [OAuthFlowError("No redirect handler provided")]))
    assert "loompa mcp login" in said


def test_the_checklist_counts_the_login_as_the_tavily_key():
    config = default_config()
    tavily = {s.id: s for s in collect_services(config, Secrets.load(None))}["tavily"]
    assert not tavily.ok and "loompa mcp login tavily" in tavily.fix
    _signed_in()
    tavily = {s.id: s for s in collect_services(config, Secrets.load(None))}["tavily"]
    assert tavily.ok and "login" in tavily.detail


def test_the_keys_list_signs_in_to_tavily_instead_of_asking_a_key(
    monkeypatch: pytest.MonkeyPatch, hub, git_repo: Path
):
    from loompa.cli.main import app
    from loompa.cli.providers import key_choices
    from loompa.factory import bootstrap_factory

    f = bootstrap_factory(git_repo, name="Demo", store=hub).factory
    signed: list[str] = []
    monkeypatch.setattr(
        "loompa.cli.mcp_servers.login_server", lambda name, out: signed.append(name) or True
    )
    monkeypatch.setattr("loompa.cli.setup.product_tools", lambda f: [])
    number = {r["name"]: i for i, r in enumerate(key_choices(f), 1)}["tavily"]
    # mode 1 (keys); mark Tavily; 1 = sign in with the account
    r = runner.invoke(app, ["setup", "--factory", "demo", "--no-test"], input=f"1\n{number}\n1\n\n")
    assert r.exit_code == 0, r.stdout
    assert signed == ["tavily"] and "Cole a chave" not in r.stdout
    assert not Secrets.load(git_repo).get("TAVILY_API_KEY")  # no key was asked or saved
