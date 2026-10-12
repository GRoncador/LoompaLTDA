"""The catalogue of platforms the factory can publish to (plan 18.1, ADR-0044 §1).

The factory deploys only where an adapter exists. A platform outside the catalogue becomes a
factory improvement, never an improvised deploy.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from loompa.config.schema import PublishConfig
from loompa.platforms.base import (
    Budget,
    Check,
    Costs,
    Env,
    Http,
    Link,
    LogEntry,
    Migration,
    Platform,
    PlatformError,
    Release,
    Requirement,
    Runner,
    RunResult,
    Status,
)
from loompa.platforms.cloudflare import CloudflarePlatform
from loompa.platforms.fake import FakePlatform
from loompa.platforms.firebase import FirebasePlatform

CATALOGUE: dict[str, type[Platform]] = {
    "firebase": FirebasePlatform,
    "cloudflare": CloudflarePlatform,
}
# What each one is good for, for a suggestion and for the founder's choice (pt-BR).
STRENGTHS = {
    "firebase": (
        "bom para apps com login, banco de dados e funções no servidor, tudo do Google; "
        "o site estático é gratuito, as funções pedem o plano por uso"
    ),
    "cloudflare": (
        "bom para sites e apps leves, com plano gratuito generoso e tráfego sem cobrança; "
        "funções no servidor também, com cota gratuita diária"
    ),
}


def make_platform(
    name: str,
    cfg: PublishConfig,
    root: Path,
    secrets: Mapping[str, str],
    *,
    runner: Runner | None = None,
    http: Http | None = None,
    slug: str = "",
) -> Platform:
    cls = FakePlatform if name == "fake" else CATALOGUE.get(name)
    if cls is None:
        raise PlatformError(f"no adapter for {name!r}")
    return cls(cfg, root, secrets, runner=runner, http=http, slug=slug)


__all__ = [
    "CATALOGUE",
    "STRENGTHS",
    "Budget",
    "Check",
    "CloudflarePlatform",
    "Costs",
    "Env",
    "FakePlatform",
    "FirebasePlatform",
    "Http",
    "Link",
    "LogEntry",
    "Migration",
    "Platform",
    "PlatformError",
    "Release",
    "Requirement",
    "RunResult",
    "Runner",
    "Status",
    "make_platform",
]
