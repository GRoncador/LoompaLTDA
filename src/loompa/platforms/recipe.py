"""A learned recipe: how code runs a platform it was not built for (plan 19.4, ADR-0046 §3).

The recipe is a YAML file in the product's repository (`.loompa/platforms/<name>.yaml`), written
by a story, reviewed like any file and approved by the founder. Code executes it, never a model:

* argv only, no shell; the first word comes from the recipe's `binaries` and never from `DENY`;
* secrets reach the subprocess as environment variables only (`env` maps the variable the CLI
  reads to the variable that holds it in the secrets file);
* the file's hash is pinned at approval: an edited recipe runs nothing until approved again;
* placeholders are a closed set (`PLACEHOLDERS`), filled by code.

Shape::

    name: vercel
    label: Vercel
    binaries: [npx]
    static: true            # the factory builds and keeps the folder (`publish.build_command`)
    env: {VERCEL_TOKEN: VERCEL_TOKEN}
    steps:                  # the founder's steps, as an adapter's requirements (ADR-0044 §4)
      - key: token
        title: Dar à fábrica uma chave só para publicar
        why: ...
        steps: [..., ...]
        links: [{label: Tokens, url: https://vercel.com/account/tokens}]
        field: Token
        env: VERCEL_TOKEN
        verify: [npx, --yes, vercel, whoami]     # optional; exit 0 = done
        manual: false
    commands:
      deploy_staging: {run: [npx, --yes, vercel, deploy, "{artefact}", --yes],
                       url: 'https://\\S+\\.vercel\\.app'}
      promote:  {run: [npx, --yes, vercel, promote, "{url}", --yes]}
      rollback: {run: [npx, --yes, vercel, rollback, "{url}", --yes]}
      status:   {run: [npx, --yes, vercel, ls], live: 'Ready'}
      logs:     {run: [...]}             # optional; each output line is a signal
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from loompa.platforms.base import (
    Check,
    Env,
    Link,
    LogEntry,
    Platform,
    PlatformError,
    Release,
    Requirement,
    Status,
)

RECIPES_DIR = Path(".loompa") / "platforms"
NAME = re.compile(r"^[a-z][a-z0-9-]{1,39}$")
BINARY = re.compile(r"^[A-Za-z0-9._-]{1,40}$")
ENV_NAME = re.compile(r"^[A-Z_][A-Z0-9_]{0,63}$")
# Programs a recipe may never run: they delete, escalate, download and run, or open a shell or
# an interpreter (any of them would make the approved text say nothing about what runs). Git is
# the Deployer's alone (ADR-0008).
DENY = frozenset(
    {
        "rm", "rmdir", "sudo", "su", "doas", "dd", "mkfs", "chmod", "chown", "chgrp", "mv",
        "curl", "wget", "scp", "ssh", "nc", "sh", "bash", "zsh", "fish", "dash", "ksh", "csh",
        "eval", "exec", "env", "xargs", "python", "python3", "node", "deno", "bun", "perl",
        "ruby", "php", "osascript", "open", "git", "launchctl", "crontab", "kill", "killall",
    }
)  # fmt: skip
PLACEHOLDERS = frozenset({"sha", "short_sha", "artefact", "release", "url", "project", "site"})
COMMANDS = ("deploy_staging", "promote", "rollback", "status", "logs")
REQUIRED = ("deploy_staging", "promote", "rollback", "status")
# what each command is for, in the founder's words (the approval card)
PURPOSE = {
    "build": "gerar a versão",
    "deploy_staging": "publicar a versão de teste",
    "promote": "pôr no ar, para os clientes, a versão de teste aprovada",
    "rollback": "voltar à versão anterior",
    "status": "conferir o que está no ar",
    "logs": "ler os registros de erro",
}
_PLACE = re.compile(r"\{([a-z_]+)\}")


class RecipeError(ValueError):
    """The recipe breaks a rule; the message says which (English, for the card's story)."""


@dataclass
class Recipe:
    name: str
    label: str
    binaries: list[str]
    commands: dict[str, dict[str, Any]]
    steps: list[dict[str, Any]] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    static: bool = True
    text: str = ""

    @property
    def digest(self) -> str:
        return hashlib.sha256(self.text.encode("utf-8")).hexdigest()

    def plain(self) -> list[str]:
        """What each command does, for the founder: purpose and the program it runs."""
        out = []
        for key in COMMANDS:
            cmd = self.commands.get(key)
            if cmd:
                out.append(f"{PURPOSE[key].capitalize()}: usa o programa {cmd['run'][0]}.")
        return out


def recipe_path(root: Path, name: str) -> Path:
    return root / RECIPES_DIR / f"{name}.yaml"


def recipes_in(root: Path) -> list[str]:
    folder = root / RECIPES_DIR
    return sorted(p.stem for p in folder.glob("*.yaml")) if folder.is_dir() else []


def parse_recipe(text: str, *, name: str = "") -> Recipe:
    """Read and check a recipe; raises `RecipeError` with every broken rule."""
    try:
        data = yaml.safe_load(text) or {}
    except yaml.YAMLError as exc:
        raise RecipeError(f"not valid YAML: {exc}") from None
    if not isinstance(data, dict):
        raise RecipeError("the recipe must be a mapping")
    problems: list[str] = []
    rname = str(data.get("name") or name)
    if not NAME.match(rname):
        problems.append(f"name {rname!r}: lowercase letters, digits and hyphens")
    if name and rname != name:
        problems.append(f"name {rname!r} differs from the file name {name!r}")
    binaries = [str(b) for b in data.get("binaries") or []]
    if not binaries:
        problems.append("binaries: list the programs the commands run")
    for b in binaries:
        if not BINARY.match(b) or "/" in b:
            problems.append(f"binary {b!r}: a program name, not a path")
        elif b.lower() in DENY:
            problems.append(f"binary {b!r} is never allowed in a recipe")
    env = {str(k): str(v) for k, v in (data.get("env") or {}).items()}
    for k, v in env.items():
        if not ENV_NAME.match(k) or not ENV_NAME.match(v):
            problems.append(f"env {k}: {v}: variable names only, never values")
    commands: dict[str, dict[str, Any]] = {}
    raw_cmds = data.get("commands") or {}
    for key in raw_cmds:
        if key not in COMMANDS:
            problems.append(f"command {key!r} is unknown (known: {', '.join(COMMANDS)})")
    for key in COMMANDS:
        raw = raw_cmds.get(key)
        if raw is None:
            if key in REQUIRED:
                problems.append(f"command {key!r} is required")
            continue
        cmd = _check_command(key, raw, binaries, problems)
        if cmd:
            commands[key] = cmd
    steps = []
    for i, st in enumerate(data.get("steps") or []):
        if not isinstance(st, dict) or not st.get("key") or not st.get("title"):
            problems.append(f"step {i + 1}: needs key and title")
            continue
        if st.get("env") and not ENV_NAME.match(str(st["env"])):
            problems.append(f"step {st['key']}: env must be a variable name")
        if st.get("verify") is not None:
            _check_command(f"step {st['key']} verify", {"run": st["verify"]}, binaries, problems)
        for link in st.get("links") or []:
            if not str((link or {}).get("url") or "").startswith("https://"):
                problems.append(f"step {st['key']}: links must be https")
        steps.append(st)
    if problems:
        raise RecipeError("; ".join(problems))
    return Recipe(
        name=rname,
        label=str(data.get("label") or rname),
        binaries=binaries,
        commands=commands,
        steps=steps,
        env=env,
        static=bool(data.get("static", True)),
        text=text,
    )


def _check_command(
    key: str, raw: Any, binaries: list[str], problems: list[str]
) -> dict[str, Any] | None:
    cmd = raw if isinstance(raw, dict) else {"run": raw}
    run = cmd.get("run")
    if not isinstance(run, list) or not run or not all(isinstance(a, (str, int)) for a in run):
        problems.append(f"{key}: `run` is a list of arguments (no shell)")
        return None
    run = [str(a) for a in run]
    if run[0] not in binaries:
        problems.append(f"{key}: {run[0]!r} is not in binaries")
    for arg in run:
        for ph in _PLACE.findall(arg):
            if ph not in PLACEHOLDERS:
                problems.append(f"{key}: unknown placeholder {{{ph}}}")
    for rx in ("url", "id", "live"):
        if cmd.get(rx) is not None:
            try:
                re.compile(str(cmd[rx]))
            except re.error:
                problems.append(f"{key}: {rx} is not a valid regex")
    return {**cmd, "run": run}


def load_recipe(root: Path, name: str) -> Recipe:
    path = recipe_path(root, name)
    if not path.is_file():
        raise RecipeError(f"no recipe file for {name}")
    return parse_recipe(path.read_text(encoding="utf-8"), name=name)


class RecipePlatform(Platform):
    """Runs a recipe the founder approved (`approved` is the pinned hash). Nothing runs when the
    file on disk is not the approved one."""

    name = "recipe"

    def __init__(self, *args: Any, approved: str = "", **kwargs: Any):
        super().__init__(*args, **kwargs)
        self.recipe = load_recipe(self.root, self.cfg.platform)
        self.name = self.recipe.name
        self.label = self.recipe.label
        self.approved = approved

    def _approved(self) -> None:
        if not self.approved or self.approved != self.recipe.digest:
            raise PlatformError(f"recipe {self.recipe.name} is not the approved one")

    def credentials(self) -> dict[str, str]:
        return {
            cli: self.secrets.get(var) or ""
            for cli, var in self.recipe.env.items()
            if self.secrets.get(var)
        }

    def builds_static(self) -> bool:
        return self.recipe.static

    def _fill(self, args: list[str], values: dict[str, str]) -> list[str]:
        out = []
        for a in args:
            # a placeholder whose value is empty fails loudly rather than run with a blank
            def put(m: re.Match[str]) -> str:
                v = values.get(m.group(1), "")
                if not v:
                    raise PlatformError(f"placeholder {{{m.group(1)}}} has no value here")
                return v

            out.append(_PLACE.sub(put, a))
        return out

    def _run(self, key: str, values: dict[str, str], *, timeout: float = 900.0) -> str:
        self._approved()
        cmd = self.recipe.commands.get(key)
        if cmd is None:
            raise PlatformError(f"recipe {self.recipe.name} has no {key} command")
        argv = self._fill(cmd["run"], values)
        if argv[0] not in self.recipe.binaries or argv[0].lower() in DENY:
            raise PlatformError(f"{argv[0]} is not allowed")
        res = self.run(argv, timeout=timeout)
        if not res.ok:
            raise PlatformError(f"{key} exited {res.code}: {res.tail()}")
        return res.out + "\n" + res.err

    def _values(self, rel: Release | None = None, sha: str = "", artefact: Path | None = None):
        sha = sha or (rel.sha if rel else "")
        return {
            "sha": sha,
            "short_sha": sha[:12],
            "artefact": str(artefact or (rel.artefact if rel else "") or ""),
            "release": rel.id if rel else "",
            "url": rel.url if rel else "",
            "project": self.cfg.project,
            "site": self.cfg.site or self.cfg.project,
        }

    def _grab(self, key: str, text: str, what: str) -> str:
        rx = self.recipe.commands[key].get(what)
        if not rx:
            return ""
        m = re.search(str(rx), text)
        if not m:
            return ""
        return m.group(1) if m.groups() else m.group(0)

    # ------------------------------------------------------------------ steps
    def requirements(self) -> list[Requirement]:
        out = []
        for st in self.recipe.steps:
            out.append(
                Requirement(
                    key=f"{self.recipe.name}.{st['key']}",
                    owner="founder",
                    title=str(st["title"]),
                    why=str(st.get("why") or ""),
                    steps=tuple(str(s) for s in st.get("steps") or ()),
                    links=tuple(
                        Link(str(lk.get("label") or "Abrir"), str(lk["url"]))
                        for lk in st.get("links") or ()
                    ),
                    key_env=str(st.get("env") or ""),
                    key_label=str(st.get("field") or ("Chave" if st.get("env") else "")),
                    manual=bool(st.get("manual"))
                    or (st.get("verify") is None and not st.get("env")),
                )
            )
        out.append(
            Requirement(
                key=f"{self.recipe.name}.recipe",
                owner="factory",
                title=f"Receita de operação de {self.recipe.label}, aprovada e ensaiada na versão de teste",
            )
        )
        return out

    def verify(self, key: str) -> Check:
        sk = key.removeprefix(f"{self.recipe.name}.")
        st = next((s for s in self.recipe.steps if s["key"] == sk), None)
        if st is None:
            raise KeyError(key)
        if st.get("env") and not self.secrets.get(str(st["env"])):
            return Check(False, "O valor ainda não foi colado.")
        if st.get("verify") is None:
            return Check(True)
        self._approved()
        argv = [str(a) for a in st["verify"]]
        res = self.run(self._fill(argv, self._values()), timeout=120)
        if not res.ok:
            return Check(
                False, "A conferência no fornecedor falhou: confira o passo e tente de novo."
            )
        return Check(True)

    # ------------------------------------------------------------------ writes
    def deploy(self, env: Env, sha: str, *, artefact: Path | None = None) -> Release:
        if env != "staging":
            raise PlatformError("production is only reached by promote()")
        out = self._run("deploy_staging", self._values(sha=sha, artefact=artefact))
        url = self._grab("deploy_staging", out, "url")
        rid = self._grab("deploy_staging", out, "id") or url or sha[:12]
        if not url:
            raise PlatformError(f"no staging url in the output: {out[-300:]}")
        return Release(
            env="staging",
            id=rid,
            url=url,
            sha=sha,
            artefact=str(artefact or ""),
            extra={"recipe": self.recipe.digest[:12]},
        )

    def promote(self, release: Release) -> Release:
        out = self._run("promote", self._values(release))
        url = self._grab("promote", out, "url") or self.cfg.production_url or release.url
        rid = self._grab("promote", out, "id") or release.id
        return Release(
            env="production",
            id=rid,
            url=url,
            sha=release.sha,
            artefact=release.artefact,
            extra={"from": release.id, "recipe": self.recipe.digest[:12]},
        )

    def rollback(self, to: Release) -> Release:
        self._run("rollback", self._values(to))
        return Release(
            env="production",
            id=to.id,
            url=to.url,
            sha=to.sha,
            artefact=to.artefact,
            extra={"rollback": True},
        )

    # ------------------------------------------------------------------- reads
    def status(self, env: Env) -> Status:
        try:
            out = self._run("status", self._values(), timeout=120)
        except PlatformError as exc:
            return Status(env=env, live=False, detail=str(exc)[:300])
        rx = self.recipe.commands["status"].get("live")
        live = bool(re.search(str(rx), out)) if rx else True
        return Status(env=env, live=live, detail="" if live else out[-300:])

    def logs(self, since: datetime) -> list[LogEntry]:
        if "logs" not in self.recipe.commands:
            return []
        out = self._run("logs", self._values(), timeout=120)
        lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
        return [
            LogEntry(
                at="",
                severity="error" if re.search(r"error|fail|exception", ln, re.I) else "warning",
                source=self.recipe.name,
                message=ln[:500],
            )
            for ln in lines[-50:]
            if re.search(r"error|fail|exception|warn", ln, re.I)
        ]
