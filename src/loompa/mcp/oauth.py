"""Signing in to a remote MCP server with the founder's account (OAuth), instead of a pasted key
(09/12, founder's request, Tavily first).

`loompa mcp login tavily` (or the Tavily line of the keys list) opens the server's sign-in page
in the browser; the page sends the browser back to a one-shot listener on
`127.0.0.1:CALLBACK_PORT`, and the tokens go to the hub (`~/.loompa/oauth/<server>.json`, owner
read/write only), for every factory. The SDK's `OAuthClientProvider` does the rest: discovery,
the client's registration, PKCE and the refresh.

An agent run never opens a browser: it uses the stored tokens and refreshes them; when the login
has expired for good the server is recorded as unavailable with the command that signs in again.
A key, when there is one, still wins: the login is for a server with no key.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
import webbrowser
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from loompa.config.secrets import hub_home

CALLBACK_PORT = 8799  # fixed: the registered client names this address as its only redirect
CALLBACK_PATH = "/callback"
LOGIN_TIMEOUT_S = 300.0
CLIENT_NAME = "Loompa LTDA"

_DONE_PAGE = (
    "<!doctype html><meta charset='utf-8'><title>Loompa</title>"
    "<body style='font-family:system-ui;padding:3em'><h2>{title}</h2><p>{text}</p></body>"
)


def store_path(url: str) -> Path:
    host = urlparse(url).netloc or url
    name = re.sub(r"[^A-Za-z0-9_.-]", "_", host) or "server"
    return hub_home() / "oauth" / f"{name}.json"


def has_login(url: str) -> bool:
    path = store_path(url)
    if not path.is_file():
        return False
    try:
        return bool((json.loads(path.read_text(encoding="utf-8")).get("tokens") or {}).get("access_token"))
    except (OSError, ValueError):
        return False


def logout(url: str) -> bool:
    path = store_path(url)
    if path.is_file():
        path.unlink()
        return True
    return False


class FileTokenStorage:
    """The SDK's `TokenStorage` on one file in the hub. It also keeps when the access token
    expires: the SDK only knows that for a token it received in this process."""

    def __init__(self, url: str):
        self.path = store_path(url)

    def _read(self) -> dict[str, Any]:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _write(self, data: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
        os.replace(tmp, self.path)

    @property
    def expires_at(self) -> float | None:
        value = self._read().get("expires_at")
        return float(value) if value is not None else None

    async def get_tokens(self) -> Any:
        from mcp.shared.auth import OAuthToken

        raw = self._read().get("tokens")
        return OAuthToken.model_validate(raw) if raw else None

    async def set_tokens(self, tokens: Any) -> None:
        data = self._read()
        data["tokens"] = tokens.model_dump(mode="json", exclude_none=True)
        data["expires_at"] = time.time() + tokens.expires_in if tokens.expires_in else None
        self._write(data)

    async def get_client_info(self) -> Any:
        from mcp.shared.auth import OAuthClientInformationFull

        raw = self._read().get("client_info")
        return OAuthClientInformationFull.model_validate(raw) if raw else None

    async def set_client_info(self, client_info: Any) -> None:
        data = self._read()
        data["client_info"] = client_info.model_dump(mode="json", exclude_none=True)
        self._write(data)


def _metadata() -> Any:
    from mcp.shared.auth import OAuthClientMetadata

    return OAuthClientMetadata(
        client_name=CLIENT_NAME,
        redirect_uris=[f"http://127.0.0.1:{CALLBACK_PORT}{CALLBACK_PATH}"],
        grant_types=["authorization_code", "refresh_token"],
        response_types=["code"],
        token_endpoint_auth_method="none",
    )


def provider(url: str, *, redirect_handler: Any = None, callback_handler: Any = None) -> Any:
    """The httpx auth of one server. Without handlers (an agent run) it only uses and refreshes
    the stored login; a server that asks for a new sign-in then fails the connection."""
    from mcp.client.auth import OAuthClientProvider

    class _Provider(OAuthClientProvider):
        async def _initialize(self) -> None:
            await super()._initialize()
            # a stored token's expiry, so a stale one is refreshed instead of sent and refused
            self.context.token_expiry_time = storage.expires_at

    storage = FileTokenStorage(url)
    return _Provider(
        server_url=url,
        client_metadata=_metadata(),
        storage=storage,
        redirect_handler=redirect_handler,
        callback_handler=callback_handler,
    )


class _Callback:
    """A one-shot listener for the browser's return from the sign-in page."""

    def __init__(self) -> None:
        self.result: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
        self.server: asyncio.base_events.Server | None = None

    async def start(self) -> None:
        self.server = await asyncio.start_server(self._serve, "127.0.0.1", CALLBACK_PORT)

    async def close(self) -> None:
        if self.server is not None:
            self.server.close()
            await self.server.wait_closed()

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        from mcp.shared.auth import AuthorizationCodeResult

        try:
            line = (await reader.readline()).decode("latin-1")
            while (await reader.readline()) not in (b"\r\n", b"\n", b""):
                pass
            target = line.split(" ")[1] if line.count(" ") >= 2 else ""
            parsed = urlparse(target)
            query = {k: v[0] for k, v in parse_qs(parsed.query).items()}
            if parsed.path != CALLBACK_PATH:
                body, status = "", "404 Not Found"
            elif query.get("code"):
                body = _DONE_PAGE.format(
                    title="Pronto, conectado.", text="Pode fechar esta aba e voltar ao terminal."
                )
                status = "200 OK"
                if not self.result.done():
                    self.result.set_result(
                        AuthorizationCodeResult(
                            code=query["code"], state=query.get("state"), iss=query.get("iss")
                        )
                    )
            else:
                why = query.get("error_description") or query.get("error") or "sem código"
                body = _DONE_PAGE.format(title="Não deu certo.", text=f"O serviço respondeu: {why}")
                status = "400 Bad Request"
                if not self.result.done():
                    self.result.set_exception(RuntimeError(f"login recusado: {why}"))
            data = body.encode()
            writer.write(
                f"HTTP/1.1 {status}\r\nContent-Type: text/html; charset=utf-8\r\n"
                f"Content-Length: {len(data)}\r\nConnection: close\r\n\r\n".encode() + data
            )
            await writer.drain()
        finally:
            writer.close()


async def login(
    url: str,
    *,
    open_url: Callable[[str], Any] = webbrowser.open,
    say: Callable[[str], Any] = print,
    timeout_s: float = LOGIN_TIMEOUT_S,
) -> list[str]:
    """Sign in to the server at `url` in the browser and keep the tokens. Returns the names of the
    tools the server offers, read with the new login (the proof it works)."""
    import httpx2
    from mcp import Client
    from mcp.client.streamable_http import streamable_http_client

    callback = _Callback()
    try:
        await callback.start()
    except OSError as exc:
        raise RuntimeError(
            f"a porta {CALLBACK_PORT} está ocupada; feche o que a usa e tente de novo"
        ) from exc

    async def redirect(auth_url: str) -> None:
        say(f"Abrindo o navegador para você entrar. Se ele não abrir, use este endereço:\n{auth_url}")
        try:
            open_url(auth_url)
        except Exception:  # noqa: BLE001 - no browser here: the address was printed
            pass

    async def wait_callback() -> Any:
        return await asyncio.wait_for(asyncio.shield(callback.result), timeout_s)

    auth = provider(url, redirect_handler=redirect, callback_handler=wait_callback)
    quiet = logging.getLogger("mcp")  # the SDK logs a whole traceback for a sign-in left unfinished
    level = quiet.level
    quiet.setLevel(logging.CRITICAL)
    try:
        timeout = httpx2.Timeout(30.0, read=300.0)
        async with (
            httpx2.AsyncClient(auth=auth, timeout=timeout) as http,
            Client(streamable_http_client(url, http_client=http), cache=None) as client,
        ):
            page = await client.list_tools()
            return [t.name for t in page.tools]
    except BaseException as exc:  # noqa: BLE001 - one plain sentence for the founder
        inner = _innermost(exc)
        if isinstance(inner, TimeoutError):
            raise RuntimeError(
                f"o login não foi concluído no navegador em {max(1, round(timeout_s / 60))} min"
            ) from None
        if isinstance(inner, RuntimeError) and str(inner).startswith("login recusado"):
            raise inner from None
        raise RuntimeError(f"o serviço recusou a conexão ({type(inner).__name__})") from None
    finally:
        quiet.setLevel(level)
        await callback.close()


def _innermost(exc: BaseException) -> BaseException:
    while isinstance(exc, BaseExceptionGroup) and exc.exceptions:  # anyio task groups wrap
        exc = exc.exceptions[0]
    return exc
