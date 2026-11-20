"""How a product runs (ADR-0048): `loompa.run.yaml` at the repository root, versioned with the
code it describes.

```yaml
interface: web                     # web: opens in a browser · none: no screens (CLI, library, API)
install: [npm, ci, "&&", npm, --prefix, functions, ci]   # optional: once per tree, again when
                                   # the lockfiles change; `&&` chains a monorepo's packages
start: [npm, run, dev, --, --port, "{port}"]   # serves the app on {port} (also given as $PORT)
ready: /                           # optional: the path that answers 200 once it is up
login:                             # optional: how the factory signs in to see screens behind it
  command: [npm, run, test:login]  # signs in at $LOOMPA_BASE_URL, writes $LOOMPA_SESSION_FILE
  env: [TEST_USER_EMAIL, TEST_USER_PASSWORD]   # names only; the values live in the secrets files
env: [SUPABASE_URL, SUPABASE_ANON_KEY, STRIPE_SECRET_KEY]   # optional: what the product reads
```

`env` names the variables the product itself reads (its outside services' keys); install,
start, tests, lint and smoke get them from the secrets files, for the environment the founder
chose for the checks (`checks.target`, plan 27.3.3; `loompa/product_env.py`).

The Architect writes it when the stack is chosen and the Developer updates it in the story that
changes how the product starts; the Inspector opens the product with it on every delivery, so a
delivery never reaches the founder with a contract that does not work. The founder's Testar button
(ADR-0047) reads the same file. No stack is known to the code: it runs what the product declares,
as an argument list (no shell), never one of the programs in `DENY`.

A factory whose config already says how to start (`quality.smoke_command`) keeps working: a
command is a `web` contract and an empty one is `none`.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import os
import re
import shlex
from dataclasses import dataclass, field
from pathlib import Path

import yaml

CONTRACT = "loompa.run.yaml"
INTERFACES = ("web", "api", "cli", "library", "docs", "none")
HEADLESS = ("api", "cli", "library", "docs")
KEYS = ("interface", "install", "start", "ready", "login", "env", "seed")
ENV_NAME = re.compile(r"^[A-Z][A-Z0-9_]{1,63}$")
PORT = "{port}"
# programs a contract may never run: they delete, escalate, download, open a shell or reach git
# (the Deployer's alone, ADR-0008). Interpreters are allowed: the product is code that runs.
DENY = frozenset(
    {
        "rm", "rmdir", "sudo", "su", "doas", "dd", "mkfs", "chmod", "chown", "chgrp", "mv",
        "curl", "wget", "scp", "ssh", "nc", "sh", "bash", "zsh", "fish", "dash", "ksh", "csh",
        "eval", "exec", "env", "xargs", "osascript", "open", "git", "launchctl", "crontab",
        "kill", "killall",
    }
)  # fmt: skip
LOCKFILES = (
    "package-lock.json",
    "npm-shrinkwrap.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "bun.lockb",
    "uv.lock",
    "poetry.lock",
    "Pipfile.lock",
    "requirements.txt",
    "Gemfile.lock",
    "composer.lock",
    "go.sum",
    "Cargo.lock",
    "pubspec.lock",
)
INSTALL_TIMEOUT_S = 900
EXAMPLE = (
    f"`{CONTRACT}` at the repository root, YAML:\n"
    "interface: web          # web, api, cli, library, docs, or none\n"
    "install: [<program>, <args>...]   # optional, installs the dependencies\n"
    'start: [<program>, <args>..., "{port}"]   # serves the app on {port}; $PORT is set too\n'
    "seed: [<program>, <args>...]      # optional, fills the data the screens show, once it is up\n"
    "ready: /                # optional, the path that answers 200 once it is up\n"
    "login:                  # optional, for screens behind a sign-in\n"
    "  command: [<program>, <args>...]   # signs in at $LOOMPA_BASE_URL with a test account "
    "and writes the session (Playwright storageState JSON: cookies and origins) to "
    "$LOOMPA_SESSION_FILE\n"
    "  env: [<SECRET_NAME>...]   # the test account's variable names, never their values\n"
    "env: [<VARIABLE_NAME>...]   # optional, the variables the product reads (its services' "
    "keys and addresses), names only: the values are the factory's secrets\n"
    "Commands are argument lists, run without a shell."
)
# what the Inspector tells the Developer (English: a model reads it)
MISSING = (
    f"no run contract: the product does not say how it starts. Add {EXAMPLE} "
    "Use the commands this project's own tooling already uses to install and serve it."
)


class ContractError(ValueError):
    """The contract breaks a rule; English, for the Developer."""


@dataclass
class RunContract:
    interface: str = "web"
    start: list[str] = field(default_factory=list)
    install: list[str] = field(default_factory=list)
    ready: str = "/"
    source: str = CONTRACT  # or "config" for `quality.smoke_command`
    login: list[str] = field(default_factory=list)  # signs in and writes the session file
    login_env: list[str] = field(default_factory=list)  # the secrets it reads, by name
    env: list[str] = field(default_factory=list)  # the product's own variables, by name
    # fills the product's data for its screens once it is up (ADR-0084 §6): a backend's
    # fixtures (`npm run db:seed`), run after `start` answers, with {port} and $PORT as there
    seed: list[str] = field(default_factory=list)

    @property
    def opens(self) -> bool:
        return self.interface == "web"

    @property
    def is_api(self) -> bool:
        return self.interface == "api"

    @property
    def is_cli(self) -> bool:
        return self.interface == "cli"

    @property
    def headless(self) -> bool:
        """Declared as a product that never has screens. `none` is not: it is also a product with
        no screens *yet*, whose first screen story still needs the design gate."""
        return self.interface in HEADLESS

    def start_argv(self, port: int) -> list[str]:
        return [a.replace(PORT, str(port)) for a in self.start]


def _argv(key: str, raw: object, problems: list[str]) -> list[str]:
    if raw is None:
        return []
    if not isinstance(raw, list) or not raw or not all(isinstance(a, (str, int)) for a in raw):
        problems.append(f"`{key}` must be a list of arguments, e.g. [npm, ci] (no shell)")
        return []
    argv = [str(a) for a in raw]
    # a monorepo chains its packages' installs with "&&" (plan 27.3.7): each part is checked
    for part in _parts(argv):
        if not part:
            problems.append(f"`{key}` has an empty part around `&&`")
        elif Path(part[0]).name.lower() in DENY:
            problems.append(f"`{key}` may not run {part[0]!r}")
    return argv


def _parts(argv: list[str]) -> list[list[str]]:
    out: list[list[str]] = [[]]
    for a in argv:
        if a == "&&":
            out.append([])
        else:
            out[-1].append(a)
    return out


def parse(text: str) -> RunContract:
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ContractError(f"{CONTRACT} is not valid YAML: {exc}") from None
    if not isinstance(data, dict):
        raise ContractError(f"{CONTRACT} must be a mapping. Expected {EXAMPLE}")
    problems: list[str] = []
    # a key the factory does not read is no setting: tamagotchi SF-051 (SP-035) wrote `capture:`
    # to change how its screens were photographed, nothing read it and the round was lost
    if extra := sorted(str(k) for k in data if k not in KEYS):
        problems.append(
            "the factory reads only " + ", ".join(f"`{k}`" for k in KEYS) + "; "
            + ", ".join(f"`{k}`" for k in extra)
            + " would do nothing, remove it"
        )
    interface = str(data.get("interface") or "").strip().lower()
    if interface not in INTERFACES:
        problems.append(f"`interface` must be one of: {', '.join(INTERFACES)}")
    start = _argv("start", data.get("start"), problems)
    install = _argv("install", data.get("install"), problems)
    seed = _argv("seed", data.get("seed"), problems)
    ready = str(data.get("ready") or "/").strip()
    if not ready.startswith("/"):
        problems.append("`ready` is a path starting with /")
    if interface in ("web", "api") and not start:
        problems.append(f"`interface: {interface}` needs `start`")
    login: list[str] = []
    login_env: list[str] = []
    if (raw := data.get("login")) is not None:
        if not isinstance(raw, dict):
            problems.append("`login` is a mapping with `command` and `env`")
        else:
            login = _argv("login.command", raw.get("command"), problems)
            if not login:
                problems.append("`login` needs `command`")
            names = raw.get("env") or []
            if not isinstance(names, list) or not all(
                isinstance(n, str) and ENV_NAME.match(n) for n in names
            ):
                problems.append("`login.env` lists variable NAMES in capitals, never values")
            else:
                login_env = list(names)
    env: list[str] = []
    if (names := data.get("env")) is not None:
        if not isinstance(names, list) or not all(
            isinstance(n, str) and ENV_NAME.match(n) for n in names
        ):
            problems.append("`env` lists variable NAMES in capitals, never values")
        else:
            env = list(dict.fromkeys(names))
    if problems:
        raise ContractError(f"{CONTRACT}: " + "; ".join(problems) + f". Expected {EXAMPLE}")
    return RunContract(
        interface=interface,
        start=start,
        install=install,
        ready=ready,
        login=login,
        login_env=login_env,
        env=env,
        seed=seed,
    )


def load(root: Path) -> RunContract | None:
    """The tree's contract; None when it has none. Raises `ContractError` when it is broken."""
    path = Path(root) / CONTRACT
    if not path.is_file():
        return None
    return parse(path.read_text(encoding="utf-8"))


def resolve(root: Path, configured: str | None) -> RunContract | None:
    """The contract in `root`, else the factory's configured command, else None (missing).
    Raises `ContractError` for a broken file."""
    found = load(root)
    if found is not None:
        return found
    if configured is None:
        return None
    command = configured.strip()
    if not command:
        return RunContract(interface="none", source="config")
    return RunContract(interface="web", start=shlex.split(command), source="config")


# ----------------------------------------------------------------- installing
def forget_install(root: Path) -> None:
    """The next `install` in `root` runs again: a suite said a dependency was missing although
    the stamp said the install had run (P4, env_repair)."""
    with contextlib.suppress(OSError):
        _stamp_path(root).unlink()


def _stamp_path(root: Path) -> Path:
    from loompa.config.secrets import hub_home

    tag = hashlib.sha1(str(Path(root).resolve()).encode()).hexdigest()[:16]
    return hub_home() / "run-stamps" / tag


# The manifests count too: a story that adds a dependency to package.json without a lockfile
# changed nothing the stamp looked at, and its tests ran without the tool (tamagotchi SF-016).
INSTALL_MANIFESTS = (
    "package.json", "pyproject.toml", "Pipfile", "Gemfile", "go.mod", "Cargo.toml",
    "composer.json",
)  # fmt: skip


def _fingerprint(root: Path, contract: RunContract) -> str:
    h = hashlib.sha1(" ".join(contract.install).encode())
    # a chained install's packages (a folder the contract names) count too (plan 27.3.7)
    folders = [""] + sorted({a for a in contract.install if (Path(root) / a).is_dir()})
    for folder in folders:
        for name in (*LOCKFILES, *INSTALL_MANIFESTS):
            p = Path(root) / folder / name
            if p.is_file():
                h.update(f"{folder}/{name}".encode())
                h.update(p.read_bytes())
    return h.hexdigest()


async def install(root: Path, contract: RunContract) -> str:
    """Run the contract's install in `root` unless it already ran there for the same lockfiles.
    "" when installed (or nothing to do); otherwise why not, in English."""
    if not contract.install:
        return ""
    stamp = _stamp_path(root)
    mark = _fingerprint(root, contract)
    with contextlib.suppress(OSError):
        done = stamp.read_text()
        # a manifest this tree wrote with no lockfile yet installs once more: the install that
        # ran before the lockfile was kept left none, and SF-004's plan waited for it (20/11)
        if done == mark + NO_LOCK or (done == mark and not _lock_missing(root)):
            return ""
    before = _root_untracked(root)
    try:
        return await _run_install(root, contract, stamp, mark)
    finally:
        # a lockfile the install wrote and git does not ignore (npm's package-lock.json in
        # a project that tracks none) is not the story's work: the finalize commit shipped it in
        # 3 of 3 deliveries of tamagotchi S-017 (13/10). Generated folders stay: the run needs
        # them, and the Testar check already asks for them in .gitignore.
        # A lockfile whose manifest this tree created or changed is the story's own: app-batucada
        # SF-004 (20/11) creates the app, its plan asks for package-lock.json, and the install's
        # copy was deleted each time; the Worker, with no shell, began rewriting it by hand from
        # node_modules, 19k characters a read.
        changed = _manifests_changed(root)
        for rel in _root_untracked(root) - before:
            if LOCK_MANIFEST.get(rel) in changed:
                continue
            with contextlib.suppress(OSError):
                (Path(root) / rel).unlink()
        if _lock_missing(root) and stamp.is_file():
            # this install writes no lockfile (a flag, another tool): not asked again
            with contextlib.suppress(OSError):
                stamp.write_text(mark + NO_LOCK)


async def ensure_installed(root: Path) -> str:
    """The tree's dependencies installed as its run contract says, before its tests run: once
    per tree and again whenever a manifest or a lockfile changes. "" when done or nothing to do
    (no contract, no install, a broken contract: the review reports those); otherwise why not.
    tamagotchi SF-016 (15/10): the accessibility tool entered package.json, the tests ran for two
    hours without it (skipped, then an impossible task), and only the review's smoke installed it."""
    try:
        contract = load(root)
    except ContractError:
        return ""
    if contract is None or not contract.install:
        return ""
    return await install(root, contract)


LOCK_MANIFEST = {
    "package-lock.json": "package.json", "npm-shrinkwrap.json": "package.json",
    "yarn.lock": "package.json", "pnpm-lock.yaml": "package.json", "bun.lockb": "package.json",
    "uv.lock": "pyproject.toml", "poetry.lock": "pyproject.toml", "Pipfile.lock": "Pipfile",
    "Gemfile.lock": "Gemfile", "composer.lock": "composer.json", "Cargo.lock": "Cargo.toml",
    "go.sum": "go.mod", "pubspec.lock": "pubspec.yaml",
}  # fmt: skip


def _manifests_changed(root: Path) -> set[str]:
    """The root manifests this tree adds or changes against its last commit."""
    import subprocess

    names = sorted(set(LOCK_MANIFEST.values()))
    try:
        out = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=all", "--", *names],
            cwd=root, capture_output=True, text=True, timeout=30, check=False,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return set()
    return {line[3:].strip() for line in out.splitlines() if line[3:].strip() in names}


NO_LOCK = "|no-lock"


def _lock_missing(root: Path) -> bool:
    """A manifest this tree created or changed has no lockfile of its tool beside it."""
    for manifest in _manifests_changed(root):
        locks = [lock for lock, m in LOCK_MANIFEST.items() if m == manifest]
        if not any((Path(root) / lock).is_file() for lock in locks):
            return True
    return False


def _root_untracked(root: Path) -> set[str]:
    """Untracked, not ignored lockfiles at the root of `root`."""
    from loompa.hygiene import new_files

    # lockfiles only: an install may also write a file the run needs (a generated config)
    return {
        p
        for p in new_files(Path(root))
        if "/" not in p and p in LOCKFILES and (Path(root) / p).is_file()
    }


async def _run_install(root: Path, contract: RunContract, stamp: Path, mark: str) -> str:
    from loompa.product_env import product_env, redact

    penv = product_env(root).values
    for part in _parts(contract.install):
        why = await _run_install_part(root, part, penv, redact)
        if why:
            return why
    stamp.parent.mkdir(parents=True, exist_ok=True)
    stamp.write_text(mark)
    return ""


SEED_TIMEOUT_S = 180


async def seed(root: Path, contract: RunContract, port: int) -> str:
    """Run the contract's `seed` against the product started on `port`: "" when it ran (or
    there is none), else what failed, for the Inspector's note."""
    from loompa.product_env import product_env, redact

    if not contract.seed:
        return ""
    penv = {**product_env(root).values, "PORT": str(port)}
    for part in _parts([a.replace(PORT, str(port)) for a in contract.seed]):
        why = await _run_install_part(root, part, penv, redact, timeout=SEED_TIMEOUT_S)
        if why:
            return why
    return ""


async def _run_install_part(  # noqa: ANN001
    root: Path, argv: list[str], penv: dict[str, str], redact, timeout: float = INSTALL_TIMEOUT_S
) -> str:
    try:
        proc = await asyncio.create_subprocess_exec(
            *argv,
            cwd=root,
            env={**os.environ, **penv},
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            stdin=asyncio.subprocess.DEVNULL,
        )
    except OSError as exc:
        return f"`{' '.join(argv)}` could not start: {exc}"
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout)
    except TimeoutError:
        with contextlib.suppress(ProcessLookupError):
            proc.kill()
        return f"`{' '.join(argv)}` took longer than {timeout:.0f}s"
    if proc.returncode != 0:
        tail = redact(out.decode("utf-8", "replace"), penv).strip()[-600:]
        return f"`{' '.join(argv)}` exited {proc.returncode}: {tail}"
    return ""
