"""Arize Phoenix as the trace viewer, on by default (Founder, 27/10; ADR-0023 amended).

The trace file (`.loompa/traces/<story>.jsonl`) stays the record. Phoenix is an extra tool on this
machine: the OTLP copy goes to `trace.otlp.endpoint` (http://localhost:6006/v1/traces by default)
and, when that endpoint is local and nothing answers, the panel starts Phoenix with `uvx` in the
background (`trace.otlp.autostart`). Phoenix is ELv2 and is never shipped with Loompa: `uvx` fetches
it on the founder's machine the first time, like any other tool he installs.
"""

from __future__ import annotations

import logging
import os
import shutil
import socket
import subprocess
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

log = logging.getLogger(__name__)

DEFAULT_ENDPOINT = "http://localhost:6006/v1/traces"
COMMAND = ["uvx", "--from", "arize-phoenix", "phoenix", "serve"]
DOCS_URL = "https://arize.com/docs/phoenix"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
PROBE_TTL_S = 60.0  # a down viewer is asked again at most once a minute

_probes: dict[tuple[str, int], tuple[float, bool]] = {}
_started: dict[int, subprocess.Popen[bytes]] = {}


def _host_port(endpoint: str) -> tuple[str, int] | None:
    u = urlparse(endpoint)
    if not u.hostname:
        return None
    return u.hostname, u.port or (443 if u.scheme == "https" else 80)


def ui_url(endpoint: str) -> str:
    """The viewer's page for an OTLP endpoint: the same scheme, host and port."""
    u = urlparse(endpoint)
    return f"{u.scheme}://{u.netloc}/" if u.netloc else ""


def is_local(endpoint: str) -> bool:
    hp = _host_port(endpoint)
    return hp is not None and hp[0] in LOCAL_HOSTS


def is_up(endpoint: str, *, fresh: bool = False) -> bool:
    """Whether something listens at the endpoint's host and port (a TCP connect, 0.5 s), cached a
    minute so a down viewer costs nothing per span."""
    hp = _host_port(endpoint)
    if hp is None:
        return False
    now = time.monotonic()
    seen = _probes.get(hp)
    if seen and not fresh and now - seen[0] < PROBE_TTL_S:
        return seen[1]
    try:
        with socket.create_connection(hp, timeout=0.5):
            up = True
    except OSError:
        up = False
    _probes[hp] = (now, up)
    return up


def can_start(endpoint: str) -> bool:
    return is_local(endpoint) and shutil.which(COMMAND[0]) is not None


def start(endpoint: str, log_dir: Path | None = None) -> bool:
    """Start Phoenix in the background on the endpoint's port, unless it answers already or this
    process started one. Its output goes to `~/.loompa/phoenix.log`. False when it cannot start
    (not a local endpoint, or no `uvx`)."""
    if is_up(endpoint, fresh=True):
        return True
    if not can_start(endpoint):
        return False
    _, port = _host_port(endpoint)  # type: ignore[misc]
    proc = _started.get(port)
    if proc is not None and proc.poll() is None:
        return True  # still coming up (the first run downloads it)
    folder = log_dir or Path.home() / ".loompa"
    folder.mkdir(parents=True, exist_ok=True)
    out = (folder / "phoenix.log").open("ab")
    try:
        _started[port] = subprocess.Popen(
            COMMAND,
            stdout=out,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            # only this machine: the spans carry prompts with the product's code
            env={**os.environ, "PHOENIX_PORT": str(port), "PHOENIX_HOST": "127.0.0.1"},
            start_new_session=True,  # it outlives the panel: it is a tool of its own
        )
    except OSError:
        log.exception("could not start Phoenix")
        return False
    finally:
        out.close()
    _probes.pop(_host_port(endpoint), None)  # type: ignore[arg-type]
    return True


def status(cfg: Any) -> dict[str, Any]:
    """What the panel shows: where it is, whether it answers, and whether it can be started."""
    endpoint = (getattr(cfg, "endpoint", "") or "").strip()
    return {
        "endpoint": endpoint,
        "enabled": bool(endpoint),
        "url": ui_url(endpoint) if endpoint else "",
        "up": bool(endpoint) and is_up(endpoint, fresh=True),
        "local": bool(endpoint) and is_local(endpoint),
        "can_start": bool(endpoint) and can_start(endpoint),
        "autostart": bool(getattr(cfg, "autostart", False)),
        "command": " ".join(COMMAND),
        "docs_url": DOCS_URL,
    }


def autostart(cfg: Any) -> None:
    """At panel start: bring Phoenix up when the factory exports to a local endpoint that does
    not answer. Never raises; the local trace goes on either way."""
    endpoint = (getattr(cfg, "endpoint", "") or "").strip()
    if not endpoint or not getattr(cfg, "autostart", False):
        return
    try:
        start(endpoint)
    except Exception:  # noqa: BLE001 - a viewer never stops the panel
        log.exception("could not start Phoenix")
