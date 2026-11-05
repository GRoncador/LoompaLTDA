"""Firebase: Hosting (+ Functions and Firestore when the product has them). ADR-0044, supplier
docs read 2026-10-12.

* staging is the `staging` preview channel of the product's site (`hosting:channel:deploy
  staging --expires 30d --json`, which returns the channel's url and the Hosting version);
* production clones **that version** to `live` (`hosting:clone SITE:@VERSION SITE:live`): the
  same artefact, no rebuild; rollback clones an older version the same way;
* Functions go to `staging_project` on staging when one is configured, and to the product's
  project on promotion;
* Firestore/Storage rules and indexes are data migrations: never part of a deploy, each one
  needs its own acceptance;
* credentials: a service account file whose path is in the secrets (`GOOGLE_APPLICATION_
  CREDENTIALS` for the CLI's subprocess only);
* cost: Google has no API that reads spend without a billing export, so it is unknown; the
  budget alert at Google is the safety net (Blaze has no hard cap).
"""

from __future__ import annotations

import json
import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

from loompa.platforms.base import (
    Budget,
    Check,
    Costs,
    Env,
    Link,
    LogEntry,
    Migration,
    Platform,
    PlatformError,
    Release,
    Requirement,
    Status,
    json_tail,
)

CHANNEL = "staging"
CHANNEL_TTL = "30d"  # the longest a preview channel may live; every staging deploy renews it
PROJECT_ID = re.compile(r"^[a-z][a-z0-9-]{4,28}[a-z0-9]$")
# Data the deploy never touches on its own: file -> (`--only` target, title for the founder)
DATA_FILES = {
    "firestore.rules": ("firestore:rules", "regras de acesso ao banco de dados"),
    "firestore.indexes.json": ("firestore:indexes", "índices do banco de dados"),
    "storage.rules": ("storage", "regras de acesso aos arquivos enviados"),
    "database.rules.json": ("database", "regras do banco em tempo real"),
}


class FirebasePlatform(Platform):
    name = "firebase"
    label = "Firebase (Google)"

    # ------------------------------------------------------------------ helpers
    @property
    def project(self) -> str:
        """The configured project, or the default one in `.firebaserc` of a product that
        already lives in Firebase (plan 27.3.2)."""
        if self.cfg.project.strip():
            return self.cfg.project.strip()
        try:
            rc = json.loads((self.root / ".firebaserc").read_text(encoding="utf-8"))
            return str((rc.get("projects") or {}).get("default") or "").strip()
        except (OSError, ValueError, AttributeError):
            return ""

    def existing(self) -> bool:
        """The product already publishes with Firebase: its `firebase.json` is the founder's and
        is kept as it is, and the project is the one it already has (plan 27.3.2, B4)."""
        return (self.root / "firebase.json").is_file()

    @property
    def site(self) -> str:
        return (self.cfg.site or self.cfg.project).strip()

    def has_functions(self) -> bool:
        return (self.root / "functions").is_dir()

    def cli(self) -> list[str]:
        return ["firebase"] if shutil.which("firebase") else ["npx", "--yes", "firebase-tools"]

    def credentials(self) -> dict[str, str]:
        path = self.secrets.get(self.cfg.credentials_env) or ""
        return {"GOOGLE_APPLICATION_CREDENTIALS": path} if path else {}

    def _fb(self, *args: str, project: str | None = None) -> list[str]:
        return [*self.cli(), *args, "--project", project or self.project, "--non-interactive"]

    # ----------------------------------------------------------------- requirements
    def requirements(self) -> list[Requirement]:
        p = self.project or "seu-projeto"
        existing = self.existing()
        project_req = (
            Requirement(
                key="firebase.project",
                owner="founder",
                title="Confirmar o projeto do Firebase",
                why=(
                    "O produto já publica num projeto do Firebase: a fábrica usa esse mesmo, "
                    "sem criar outro."
                ),
                steps=(
                    "Abra o console do Firebase com a sua conta Google.",
                    "Confira que o identificador abaixo é o do projeto em que o produto já está.",
                    "Se for outro, cole aqui o identificador certo.",
                ),
                links=(Link("Console do Firebase", "https://console.firebase.google.com/"),),
                key_env="config:publish.project",
                key_label="Identificador do projeto",
            )
            if existing
            else None
        )
        reqs = [
            project_req
            or Requirement(
                key="firebase.project",
                owner="founder",
                title="Criar o projeto no Firebase",
                why="O site fica dentro de um projeto do Firebase, que é seu e fica na sua conta.",
                steps=(
                    "Abra o console do Firebase com a sua conta Google.",
                    "Clique em criar projeto e dê o nome do produto.",
                    "Copie o identificador do projeto, que aparece embaixo do nome, e cole aqui.",
                ),
                links=(Link("Console do Firebase", "https://console.firebase.google.com/"),),
                key_env="config:publish.project",
                key_label="Identificador do projeto",
            ),
            Requirement(
                key="firebase.credentials",
                owner="founder",
                title="Dar à fábrica uma chave só para publicar",
                why=(
                    "Com ela a fábrica publica a versão de teste sozinha; a chave só serve para "
                    "publicar e fica guardada no seu computador, longe dos modelos."
                ),
                steps=(
                    "Abra a página de contas de serviço do projeto.",
                    "Crie uma conta de serviço chamada loompa-deploy.",
                    "Dê a ela o papel Firebase Hosting Admin"
                    + (
                        ", e também Cloud Functions Admin e Service Account User."
                        if self.has_functions()
                        else "."
                    ),
                    "Na conta criada, abra Chaves, adicione uma chave do tipo JSON e baixe.",
                    "Abra o arquivo baixado, copie todo o conteúdo e cole aqui.",
                ),
                links=(
                    Link(
                        "Contas de serviço",
                        f"https://console.cloud.google.com/iam-admin/serviceaccounts?project={p}",
                    ),
                ),
                key_env=self.cfg.credentials_env,
                key_label="Conteúdo da chave",
                key_kind="json",
            ),
            Requirement(
                key="firebase.budget",
                owner="founder",
                title="Criar um alerta de gastos no Google",
                why=(
                    "O Google não tem teto de gastos: o alerta avisa você por e-mail se a conta "
                    "do servidor passar do valor escolhido, mesmo com a fábrica desligada."
                ),
                steps=(
                    "Abra a página de orçamentos do faturamento do Google Cloud.",
                    "Crie um orçamento para o projeto do produto"
                    + (
                        f" de até US$ {self.cfg.budget_usd_month:.0f} por mês"
                        if self.cfg.budget_usd_month
                        else ""
                    )
                    + ", com alertas em 50%, 90% e 100%.",
                    "Volte aqui e confirme.",
                ),
                links=(
                    Link(
                        "Orçamentos e alertas", "https://console.cloud.google.com/billing/budgets"
                    ),
                ),
                manual=not (self.cfg.billing_account and shutil.which("gcloud")),
            ),
        ]
        if self.has_functions():
            reqs.insert(
                1,
                Requirement(
                    key="firebase.blaze",
                    owner="founder",
                    title="Ativar o plano de pagamento por uso",
                    why=(
                        "As funções do servidor só rodam no plano Blaze, que cobra pelo uso e tem "
                        "uma cota gratuita mensal."
                    ),
                    steps=(
                        "Abra a página de uso e cobrança do projeto.",
                        "Escolha o plano Blaze e ligue um cartão.",
                        "Volte aqui e confirme.",
                    ),
                    links=(
                        Link(
                            "Uso e cobrança",
                            f"https://console.firebase.google.com/project/{p}/usage/details",
                        ),
                    ),
                    manual=True,
                ),
            )
        reqs.append(
            Requirement(
                key="firebase.files",
                owner="factory",
                title=(
                    "Conferir a configuração do Firebase que o produto já tem (firebase.json), "
                    f"sem reescrevê-la: o Hosting serve a pasta gerada pelo build "
                    f"({self.cfg.output_dir}) e há um comando de build que gera essa pasta"
                ),
            )
            if existing
            else Requirement(
                key="firebase.files",
                owner="factory",
                title=(
                    "Arquivos de publicação do Firebase: a configuração do Hosting apontando para "
                    f"a pasta gerada pelo build ({self.cfg.output_dir}), o projeto padrão "
                    f"({self.project or 'o do fundador'}) e um comando de build que gera essa pasta"
                ),
            )
        )
        return reqs

    def verify(self, key: str) -> Check:
        if key == "firebase.project":
            if not self.project:
                return Check(False, "O identificador do projeto ainda não foi colado.")
            if not PROJECT_ID.match(self.project):
                return Check(
                    False,
                    "O identificador parece incompleto: são letras minúsculas, números e "
                    "hífens, como meu-produto-1a2b3.",
                )
            return Check(True)
        if key == "firebase.credentials":
            path = self.secrets.get(self.cfg.credentials_env) or ""
            if not path or not Path(path).is_file():
                return Check(False, "A chave ainda não foi colada.")
            if not self.project:
                return Check(False, "Falta primeiro o identificador do projeto.")
            res = self.run(self._fb("hosting:sites:list", "--json"), timeout=120)
            if not res.ok:
                return Check(
                    False,
                    "A chave não conseguiu abrir o projeto: confira se ela é deste projeto e se "
                    "tem o papel Firebase Hosting Admin.",
                )
            return Check(True)
        if key == "firebase.budget":
            got = self.budget()
            if got.known:
                return Check(got.has_alert, "" if got.has_alert else "Nenhum orçamento encontrado.")
            return Check(True)  # manual: the founder confirmed it
        if key == "firebase.blaze":
            return Check(True)  # manual
        raise KeyError(key)

    # ------------------------------------------------------------------------ writes
    def deploy(self, env: Env, sha: str, *, artefact: Path | None = None) -> Release:
        if env != "staging":
            raise PlatformError("production is only reached by promote()")
        res = self.must(
            [
                *self._fb("hosting:channel:deploy", CHANNEL, "--expires", CHANNEL_TTL),
                "--json",
            ]
        )
        info = _channel_info(json_tail(res.out), self.site)
        if self.has_functions() and self.cfg.staging_project:
            self.must(
                [*self._fb("deploy", "--only", "functions", project=self.cfg.staging_project)]
            )
        return Release(
            env="staging",
            id=str(info.get("version") or ""),
            url=str(info.get("url") or ""),
            sha=sha,
            extra={"expires": info.get("expireTime", "")},
        )

    def promote(self, release: Release) -> Release:
        if not release.id:
            raise PlatformError("the staging release has no Hosting version to clone")
        self.must([*self._fb("hosting:clone", f"{self.site}:@{release.id}", f"{self.site}:live")])
        if self.has_functions():
            self.must([*self._fb("deploy", "--only", "functions")])
        return Release(
            env="production",
            id=release.id,
            url=f"https://{self.site}.web.app",
            sha=release.sha,
            extra={"from": release.id},
        )

    def rollback(self, to: Release) -> Release:
        self.must([*self._fb("hosting:clone", f"{self.site}:@{to.id}", f"{self.site}:live")])
        return Release(
            env="production",
            id=to.id,
            url=f"https://{self.site}.web.app",
            sha=to.sha,
            extra={"rollback": True},
        )

    def migrations(self, changed: list[str]) -> list[Migration]:
        out = []
        for name, (target, title) in DATA_FILES.items():
            if name in changed:
                out.append(Migration(key=target, title=title, files=[name]))
        return out

    def apply_migration(self, migration: Migration) -> None:
        self.must([*self._fb("deploy", "--only", migration.key)])

    # ------------------------------------------------------------------------- reads
    def status(self, env: Env) -> Status:
        res = self.run([*self._fb("hosting:channel:list"), "--json"], timeout=120)
        if not res.ok:
            return Status(env=env, live=False, detail=res.tail(300))
        want = "live" if env == "production" else CHANNEL
        for ch in _channels(json_tail(res.out)):
            if str(ch.get("name") or "").rsplit("/", 1)[-1] == want:
                version = str(((ch.get("release") or {}).get("version") or {}).get("name") or "")
                return Status(
                    env=env,
                    live=True,
                    version=version.rsplit("/", 1)[-1],
                    url=str(ch.get("url") or ""),
                )
        return Status(env=env, live=False, detail=f"no {want} channel")

    def logs(self, since: datetime) -> list[LogEntry]:
        if not self.has_functions():
            return []  # Hosting has no logs the CLI or the MCP server reads (docs, 2026-10-12)
        res = self.run([*self._fb("functions:log", "--lines", "200"), "--json"], timeout=120)
        if not res.ok:
            raise PlatformError(f"functions:log exited {res.code}: {res.tail(300)}")
        try:
            data = json_tail(res.out)
        except PlatformError:
            return []
        out = []
        for e in _entries(data):
            at = str(e.get("timestamp") or e.get("time") or "")
            if at and at < since.isoformat():
                continue
            sev = str(e.get("severity") or e.get("level") or "INFO").upper()
            text = e.get("textPayload") or e.get("message") or e.get("jsonPayload") or ""
            out.append(
                LogEntry(
                    at=at,
                    severity="error"
                    if sev in ("ERROR", "CRITICAL", "ALERT", "EMERGENCY")
                    else "warning"
                    if sev == "WARNING"
                    else "info",
                    source="functions",
                    message=str(text)[:500],
                )
            )
        return out

    def costs(self, start: datetime, end: datetime) -> Costs:
        return Costs(
            known=False,
            reason=(
                "o Google não informa o gasto do Firebase por programa; o alerta de orçamento "
                "no Google avisa você se passar do valor"
            ),
        )

    def budget(self) -> Budget:
        if not (self.cfg.billing_account and shutil.which("gcloud")):
            return Budget(known=False, reason="o alerta de orçamento é conferido por você")
        res = self.run(
            [
                "gcloud",
                "billing",
                "budgets",
                "list",
                f"--billing-account={self.cfg.billing_account}",
                "--format=json",
            ],
            timeout=60,
        )
        if not res.ok:
            return Budget(known=False, reason="não consegui ler os orçamentos do Google")
        try:
            data = json_tail(res.out)
        except PlatformError:
            data = []
        return Budget(known=True, has_alert=bool(data))


def _channel_info(data: Any, site: str) -> dict[str, Any]:
    """`{"status": "success", "result": {SITE: {site, url, version, expireTime}}}`."""
    result = data.get("result", data) if isinstance(data, dict) else {}
    if not isinstance(result, dict) or not result:
        raise PlatformError(f"unexpected channel deploy output: {str(data)[:300]}")
    info = result.get(site) or next(iter(result.values()))
    if not isinstance(info, dict) or not info.get("url"):
        raise PlatformError(f"channel deploy returned no url: {str(data)[:300]}")
    return info


def _channels(data: Any) -> list[dict[str, Any]]:
    result = data.get("result", data) if isinstance(data, dict) else data
    if isinstance(result, dict):
        result = result.get("channels") or []
    return [c for c in result or [] if isinstance(c, dict)]


def _entries(data: Any) -> list[dict[str, Any]]:
    result = data.get("result", data) if isinstance(data, dict) else data
    if isinstance(result, dict):
        result = result.get("entries") or result.get("logs") or []
    return [e for e in result or [] if isinstance(e, dict)]
