"""The panel's shutdown with a websocket open (ADR-0047 finding, 12/10): uvicorn waited for the
connection forever, a second Ctrl+C forced the exit and `hub.shutdown()` never ran, so engines,
the founder's test servers and the database were left to the process's death."""

from __future__ import annotations

import asyncio
import socket
from pathlib import Path

import websockets

from loompa.dashboard.app import Hub, create_app, server_config
from loompa.factory import bootstrap_factory


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


async def test_a_shutdown_with_a_websocket_open_still_closes_the_hub(
    git_repo: Path, hub, monkeypatch
):
    import uvicorn

    bootstrap_factory(git_repo, name="Demo HQ", store=hub)
    closed: list[bool] = []
    real = Hub.shutdown

    async def shutdown(self: Hub) -> None:
        await real(self)
        closed.append(True)

    monkeypatch.setattr(Hub, "shutdown", shutdown)
    port = _free_port()
    server = uvicorn.Server(
        server_config(create_app(dry_run=True, run_engine=False, store=hub), "127.0.0.1", port)
    )
    server.install_signal_handlers = lambda: None  # type: ignore[method-assign]
    serving = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.05)
    async with websockets.connect(f"ws://127.0.0.1:{port}/ws") as ws:
        assert "hello" in await ws.recv()
        server.should_exit = True  # what the first Ctrl+C does
        await asyncio.wait_for(serving, timeout=15)
    assert closed == [True]
