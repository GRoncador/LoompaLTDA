"""The interface every platform adapter keeps (plan 18.1, ADR-0044 §1).

Writes go through the provider's CLI or REST API, run by code with exit codes and no tokens;
a model never picks a deploy call and never holds a write credential. Each adapter is written
against the supplier's current docs (the ADR's "Supplier docs" section lists what was read).

Texts a founder reads (`Requirement.title/why/steps`, `Check.missing`, `Costs.reason`) are
pt-BR and pass `audit_executive_text`; links travel apart from the text, in `links`.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from loompa.config.schema import PublishConfig

Env = Literal["staging", "production"]
Owner = Literal["factory", "founder"]


class PlatformError(RuntimeError):
    """A provider call failed. Technical: it goes to the trace and the upkeep register, never to
    the founder as is."""


@dataclass(frozen=True)
class Link:
    label: str  # pt-BR
    url: str


@dataclass(frozen=True)
class Requirement:
    """One thing that must exist before a deploy. `factory` items are files and checks the
    factory makes in the environment story; `founder` items need the founder's identity or card
    (account, billing, token, terms) and become guided cards (ADR-0044 §4)."""

    key: str
    owner: Owner
    title: str  # pt-BR, short
    why: str = ""  # pt-BR, one sentence
    steps: tuple[str, ...] = ()  # pt-BR, numbered in the card
    links: tuple[Link, ...] = ()
    key_env: str = ""  # a pasted value goes to this variable of the secrets file
    key_label: str = ""  # pt-BR label of the field
    key_kind: Literal["text", "json"] = "text"  # json: a credentials file, kept outside the repo
    manual: bool = False  # no code can check it: the founder confirms it was done

    def as_dict(self) -> dict[str, Any]:
        out = asdict(self)
        out["links"] = [asdict(link) for link in self.links]
        out["steps"] = list(self.steps)
        return out


@dataclass
class Check:
    ok: bool
    missing: str = ""  # pt-BR: what is still missing, in plain words


@dataclass
class Release:
    env: Env
    id: str  # the provider's id: a Hosting version, a Worker version, a Pages deployment
    url: str = ""
    sha: str = ""  # the commit it was built from
    at: str = field(default_factory=lambda: datetime.now(UTC).isoformat(timespec="seconds"))
    artefact: str = ""  # Pages: the kept build folder that production uploads again
    extra: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Release:
        keys = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in data.items() if k in keys})


@dataclass
class Status:
    env: Env
    live: bool
    version: str = ""
    url: str = ""
    detail: str = ""  # technical, for the register


@dataclass
class LogEntry:
    at: str
    severity: Literal["error", "warning", "info"]
    source: str  # functions, worker, hosting, uptime…
    message: str


@dataclass
class Costs:
    known: bool
    usd: float = 0.0
    start: str = ""
    end: str = ""
    reason: str = ""  # pt-BR: why it is unknown
    lines: list[tuple[str, float]] = field(default_factory=list)


@dataclass
class Budget:
    known: bool
    has_alert: bool = False
    reason: str = ""  # pt-BR


@dataclass
class Migration:
    """A change to data that may not be undone (rules, indexes, schemas): never automatic, it
    needs the founder's acceptance of its own (ADR-0044 §5)."""

    key: str
    title: str  # pt-BR
    files: list[str] = field(default_factory=list)


@dataclass
class RunResult:
    code: int
    out: str = ""
    err: str = ""

    @property
    def ok(self) -> bool:
        return self.code == 0

    def tail(self, n: int = 1200) -> str:
        return (self.err or self.out)[-n:]


Runner = Callable[[list[str], Path, Mapping[str, str], float], RunResult]
Http = Callable[[str, str, Mapping[str, str]], tuple[int, Any]]  # method, url, headers


def run_subprocess(argv: list[str], cwd: Path, env: Mapping[str, str], timeout: float) -> RunResult:
    try:
        proc = subprocess.run(
            argv,
            cwd=cwd,
            env={**os.environ, **env},
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError:
        return RunResult(127, "", f"{argv[0]} not found")
    except subprocess.TimeoutExpired:
        return RunResult(124, "", f"{argv[0]} timed out after {timeout:.0f}s")
    return RunResult(proc.returncode, proc.stdout or "", proc.stderr or "")


def http_json(method: str, url: str, headers: Mapping[str, str]) -> tuple[int, Any]:
    import httpx

    try:
        r = httpx.request(method, url, headers=dict(headers), timeout=20)
    except httpx.HTTPError as exc:
        return 0, {"error": str(exc)}
    try:
        return r.status_code, r.json()
    except ValueError:
        return r.status_code, {"text": r.text[:2000]}


def json_tail(text: str) -> Any:
    """The JSON a CLI printed, even after a banner or warnings before it."""
    text = text.strip()
    for start in (m.start() for m in re.finditer(r"^[\[{]", text, re.M)):
        try:
            return json.loads(text[start:])
        except ValueError:
            continue
    raise PlatformError(f"no JSON in the output: {text[-300:]}")


class Platform(ABC):
    """One supported platform. Construct with the factory's publish config, its root, the
    secrets (the adapter injects them into the subprocess only) and, in tests, a fake runner."""

    name: str = ""
    label: str = ""  # pt-BR, for the founder

    def __init__(
        self,
        cfg: PublishConfig,
        root: Path,
        secrets: Mapping[str, str],
        *,
        runner: Runner | None = None,
        http: Http | None = None,
        slug: str = "",
    ):
        self.cfg = cfg
        self.root = root
        self.secrets = secrets
        self.runner = runner or run_subprocess
        self.http = http or http_json
        self.slug = slug

    # ------------------------------------------------------------------ what must exist
    @abstractmethod
    def requirements(self) -> list[Requirement]: ...

    def guide(self, key: str) -> Requirement:
        for r in self.requirements():
            if r.key == key:
                return r
        raise KeyError(key)

    @abstractmethod
    def verify(self, key: str) -> Check: ...

    # -------------------------------------------------------------------------- writes
    @abstractmethod
    def deploy(self, env: Env, sha: str, *, artefact: Path | None = None) -> Release: ...

    @abstractmethod
    def promote(self, release: Release) -> Release: ...

    @abstractmethod
    def rollback(self, to: Release) -> Release: ...

    def migrations(self, changed: list[str]) -> list[Migration]:
        return []

    def apply_migration(self, migration: Migration) -> None:
        raise PlatformError(f"{self.name} has no migration {migration.key}")

    # --------------------------------------------------------------------------- reads
    @abstractmethod
    def status(self, env: Env) -> Status: ...

    def logs(self, since: datetime) -> list[LogEntry]:
        return []

    def costs(self, start: datetime, end: datetime) -> Costs:
        return Costs(known=False, reason="esta plataforma não informa o gasto por programa")

    def budget(self) -> Budget:
        return Budget(known=False, reason="o alerta de orçamento é conferido por você")

    # ------------------------------------------------------------------------- helpers
    def builds_static(self) -> bool:
        """The deploy uploads a built folder (Hosting, Pages), so the build runs first."""
        return True

    def run(
        self, argv: list[str], *, timeout: float = 900.0, env: Mapping[str, str] | None = None
    ) -> RunResult:
        return self.runner(argv, self.root, {**self.credentials(), **dict(env or {})}, timeout)

    def must(self, argv: list[str], *, timeout: float = 900.0) -> RunResult:
        res = self.run(argv, timeout=timeout)
        if not res.ok:
            raise PlatformError(f"{' '.join(argv[:4])} exited {res.code}: {res.tail()}")
        return res

    @abstractmethod
    def credentials(self) -> dict[str, str]:
        """The variables the CLI reads, from the secrets; only for the subprocess."""
