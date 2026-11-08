"""A red suite whose cause is the machine, not the product (P4, 08/11).

Tamagotchi SB-018 (06-07/11): the base's suite went red with 98 failures, all from Playwright's
"Executable doesn't exist" (the browser of the installed Playwright version was not downloaded).
The line filed "Consertar a versão principal: 134 verificações" as a product fix, and the Worker
spent 46% of the plan's allowance of those days looking for a browser, five runs on tier 1.

Here a suite's output is read for the few causes that are the environment's by their own words.
A known repair (download the browser, run the install again) is tried once and the suite runs
again; what has no repair, or did not heal, goes to the founder as a plain note, never a card.
"""

from __future__ import annotations

import json
import logging
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

REPAIR_TIMEOUT_S = 600


@dataclass(frozen=True)
class EnvCause:
    key: str
    # founder-facing (pt-BR): what is missing on the machine, without paths or error names
    what: str


# Matched on the suite's own words. Only causes that cannot be the product's code: a missing
# browser download, a dependency that is not installed, a program the machine does not have.
PLAYWRIGHT_BROWSER = EnvCause(
    "playwright_browser", "o navegador que os testes de tela usam não está baixado nesta máquina"
)
MISSING_PACKAGE = EnvCause(
    "missing_package", "uma dependência do produto não está instalada nesta máquina"
)
MISSING_PROGRAM = EnvCause(
    "missing_program", "falta um programa nesta máquina para rodar os testes"
)

_SIGNS: tuple[tuple[EnvCause, re.Pattern[str]], ...] = (
    (
        PLAYWRIGHT_BROWSER,
        re.compile(
            r"Executable doesn't exist at \S*ms-playwright|Looks like Playwright .{0,40}was just "
            r"installed or updated|Please run the following command to download new browsers",
            re.I,
        ),
    ),
    (
        MISSING_PACKAGE,
        # a bare package name (not ./ or ../, which is the product's own file)
        re.compile(
            r"Cannot find (?:module|package) '(?![./])[^']+'"
            r"|ModuleNotFoundError: No module named '[^']+'",
        ),
    ),
    (
        MISSING_PROGRAM,
        re.compile(r"\bspawn \S+ ENOENT\b|: command not found\b|\bnot found in PATH\b"),
    ),
)


def environment_cause(output: str) -> EnvCause | None:
    """The environment's cause a red suite names, or None (a failure of the product)."""
    for cause, sign in _SIGNS:
        if sign.search(output or ""):
            return cause
    return None


def _uses_playwright(root: Path) -> str:
    """The kind of tree ("node" or "python") that depends on Playwright, else ""."""
    try:
        pkg = json.loads((root / "package.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pkg = {}
    if isinstance(pkg, dict) and any(
        "playwright" in name
        for key in ("dependencies", "devDependencies")
        for name in (pkg.get(key) or {})
    ):
        return "node"
    for name in ("pyproject.toml", "requirements.txt", "requirements-dev.txt"):
        try:
            if "playwright" in (root / name).read_text(encoding="utf-8").lower():
                return "python"
        except OSError:
            continue
    return ""


def repair_command(root: Path, cause: EnvCause) -> list[str] | None:
    """The command that repairs `cause` in `root`, or None (only a person can)."""
    if cause is PLAYWRIGHT_BROWSER:
        kind = _uses_playwright(root)
        if kind == "node" and shutil.which("npx"):
            return ["npx", "--yes", "playwright", "install", "chromium"]
        if kind == "python":
            if (root / "uv.lock").is_file() and shutil.which("uv"):
                return ["uv", "run", "playwright", "install", "chromium"]
            if shutil.which("python3"):
                return ["python3", "-m", "playwright", "install", "chromium"]
    return None


async def repair(root: Path, cause: EnvCause) -> bool:
    """Try the known repair once: True when it ran and ended well. A missing package runs the
    run contract's install again, whatever its stamp says (the stamp said it was installed)."""
    from loompa.aci.runner import run_command

    if cause is MISSING_PACKAGE:
        from loompa import run_contract

        try:
            contract = run_contract.load(root)
        except run_contract.ContractError:
            return False
        if contract is None or not contract.install:
            return False
        run_contract.forget_install(root)
        return not await run_contract.install(root, contract)
    argv = repair_command(root, cause)
    if argv is None:
        return False
    import shlex

    res = await run_command(shlex.join(argv), root, timeout=REPAIR_TIMEOUT_S)
    if res.returncode != 0 or res.timed_out:
        log.warning("environment repair %s failed in %s: %s", cause.key, root, res.output[-500:])
        return False
    return True
