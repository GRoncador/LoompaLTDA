"""Signing in to see screens behind a login, without going around the product's security (plan,
"Revisão de telas atrás de login").

The product teaches how to get in; the factory only runs it:
- the run contract's `login.command` (the product's own code, written in a story and reviewed)
  signs in to the product the factory serves on this machine with a test account and writes the
  session as Playwright's `storageState` JSON (`cookies` and `origins` with `localStorage`);
- the account's values come from the secrets files by the names in `login.env`, and only this
  process receives them: no model reads them, no tool profile reaches them, and every tool result
  is masked before a model sees it;
- only a local address: the factory refuses to sign in anywhere but `127.0.0.1` / `localhost`;
- the session lives in a temporary folder outside the repository and every worktree, read once by
  the browser that photographs the screens and deleted when the comparison ends. Each review
  signs in again.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import shutil
import tempfile
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from loompa.config.secrets import redact_secrets
from loompa.run_contract import RunContract

LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
LOGIN_TIMEOUT_S = 120
# what the login command inherits besides its own variables: enough to run a program, nothing of
# the factory's (the provider keys stay out)
BASE_ENV = ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "SYSTEMROOT", "NODE_PATH", "VIRTUAL_ENV")


class SignInError(RuntimeError):
    """Why the factory could not sign in, in English (the Inspector's report)."""


@dataclass
class Session:
    """A signed-in browser state: cookies and each origin's `localStorage`."""

    cookies: list[dict[str, Any]] = field(default_factory=list)
    storage: dict[str, dict[str, str]] = field(default_factory=dict)  # origin -> key -> value

    def storage_for(self, url: str) -> dict[str, str]:
        p = urlparse(url)
        return dict(self.storage.get(f"{p.scheme}://{p.netloc}", {}))


def is_local(url: str) -> bool:
    return (urlparse(url).hostname or "") in LOCAL_HOSTS


def parse_state(raw: str) -> Session:
    """A Playwright `storageState` file, kept to local cookies and local origins."""
    try:
        data = json.loads(raw)
    except ValueError:
        raise SignInError(
            "the session file is not JSON (expected Playwright storageState)"
        ) from None
    if not isinstance(data, dict):
        raise SignInError("the session file must be a JSON object with `cookies` and `origins`")
    cookies = []
    for c in data.get("cookies") or []:
        if not isinstance(c, dict) or not c.get("name"):
            continue
        domain = str(c.get("domain") or "").lstrip(".")
        if domain and domain not in LOCAL_HOSTS:
            continue  # a cookie for somewhere else never enters the browser
        cookies.append(
            {
                k: c[k]
                for k in (
                    "name",
                    "value",
                    "domain",
                    "path",
                    "expires",
                    "httpOnly",
                    "secure",
                    "sameSite",
                )
                if k in c
            }
        )
    storage: dict[str, dict[str, str]] = {}
    for o in data.get("origins") or []:
        if not isinstance(o, dict) or not is_local(str(o.get("origin") or "")):
            continue
        entries = {
            str(e.get("name")): str(e.get("value") or "")
            for e in o.get("localStorage") or []
            if isinstance(e, dict) and e.get("name")
        }
        storage[str(o["origin"]).rstrip("/")] = entries
    if not cookies and not storage:
        raise SignInError("the session file holds no cookie and no local storage for this address")
    return Session(cookies=cookies, storage=storage)


def login_env(
    contract: RunContract,
    secrets: Mapping[str, str],
    base_url: str,
    out: Path,
    root: Path | None = None,
) -> dict[str, str]:
    env = {k: v for k in BASE_ENV if (v := os.environ.get(k))}
    missing = [n for n in contract.login_env if not secrets.get(n)]
    if missing:
        raise SignInError(
            "the test account is not set up: missing " + ", ".join(missing) + " in the secrets"
        )
    from loompa.product_env import resolve

    # the product's own variables too: its login page talks to the same services (27.3.3)
    if contract.env:
        from loompa.product_env import factory_root

        target = "undecided"
        if root is not None and (home := factory_root(root)):
            from loompa.config.store import load_config

            with contextlib.suppress(Exception):
                target = load_config(home).checks.target
        env.update(resolve(contract.env, target, secrets).values)
    env.update({n: str(secrets.get(n)) for n in contract.login_env})
    env.update(LOOMPA_BASE_URL=base_url, LOOMPA_SESSION_FILE=str(out), CI="1")
    return env


async def sign_in(
    root: Path, contract: RunContract, base_url: str, secrets: Mapping[str, str], folder: Path
) -> Session:
    """Run the product's login command against the product served at `base_url`; the session it
    wrote. Raises `SignInError` (secrets masked)."""
    if not contract.login:
        raise SignInError("the run contract has no `login`")
    if not is_local(base_url):
        raise SignInError(f"the factory signs in only on this machine, not at {base_url}")
    out = folder / "session.json"
    env = login_env(contract, secrets, base_url, out, root)
    values = [str(secrets.get(n)) for n in contract.login_env]
    values += [v for k, v in env.items() if k in contract.env]
    try:
        proc = await asyncio.create_subprocess_exec(
            *contract.login,
            cwd=root,
            env=env,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            stdin=asyncio.subprocess.DEVNULL,
        )
    except OSError as exc:
        raise SignInError(f"`{' '.join(contract.login)}` could not start: {exc}") from None
    try:
        text, _ = await asyncio.wait_for(proc.communicate(), LOGIN_TIMEOUT_S)
    except TimeoutError:
        with contextlib.suppress(ProcessLookupError):
            proc.kill()
        raise SignInError(
            f"`{' '.join(contract.login)}` took longer than {LOGIN_TIMEOUT_S}s"
        ) from None
    if proc.returncode != 0:
        tail = redact_secrets(text.decode("utf-8", "replace").strip()[-600:], values)
        raise SignInError(f"`{' '.join(contract.login)}` exited {proc.returncode}: {tail}")
    if not out.is_file():
        raise SignInError("the login command wrote no session to $LOOMPA_SESSION_FILE")
    return parse_state(out.read_text(encoding="utf-8"))


@contextlib.asynccontextmanager
async def signed_in(
    root: Path, contract: RunContract, base_url: str, secrets: Mapping[str, str]
) -> AsyncIterator[Session]:
    """A session for one comparison, its folder deleted on the way out whatever happens."""
    folder = Path(tempfile.mkdtemp(prefix="loompa-session-"))
    try:
        yield await sign_in(root, contract, base_url, secrets, folder)
    finally:
        shutil.rmtree(folder, ignore_errors=True)
