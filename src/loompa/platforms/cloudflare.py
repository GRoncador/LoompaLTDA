"""Cloudflare: Pages (a built folder) or Workers (a script). ADR-0044, supplier docs read
2026-10-12.

Pages
* staging: `wrangler pages deploy DIR --branch staging` (any branch but the production one is a
  preview); the built folder is kept beside the release;
* production: the **same kept folder** uploaded to the production branch (Wrangler has no
  promote); rollback: `POST …/pages/projects/{name}/deployments/{id}/rollback`, to an earlier
  production deployment.

Workers
* staging: `wrangler versions upload --preview-alias staging` (a version with a preview URL,
  serving no traffic);
* production: `wrangler versions deploy ID@100% -y`, that exact version; rollback: `wrangler
  rollback ID`.

Credentials: an API token and the account id, injected into Wrangler's subprocess only.
Cost: the billable usage API is alpha and restricted; when the token cannot read it, the cost is
unknown and the founder's billing notification is the safety net.
"""

from __future__ import annotations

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
    Platform,
    PlatformError,
    Release,
    Requirement,
    Status,
    json_tail,
)

API = "https://api.cloudflare.com/client/v4"
STAGING_BRANCH = "staging"
PAGES_URL = re.compile(r"https://[\w.-]+\.pages\.dev\S*")
WORKERS_URL = re.compile(r"https://[\w.-]+\.workers\.dev\S*")
UUID = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b")
ACCOUNT_ID = re.compile(r"^[0-9a-f]{32}$")


class CloudflarePlatform(Platform):
    name = "cloudflare"
    label = "Cloudflare"

    @property
    def project(self) -> str:
        return (self.cfg.project or self.slug).strip()

    @property
    def workers(self) -> bool:
        return self.cfg.cloudflare_kind == "workers"

    def builds_static(self) -> bool:
        return not self.workers

    def existing(self) -> bool:
        """The product already deploys with Wrangler: its config is the founder's and is kept as
        it is (plan 27.3.2)."""
        return any(
            (self.root / n).is_file() for n in ("wrangler.toml", "wrangler.json", "wrangler.jsonc")
        )

    def cli(self) -> list[str]:
        return ["wrangler"] if shutil.which("wrangler") else ["npx", "--yes", "wrangler"]

    def credentials(self) -> dict[str, str]:
        out = {}
        if token := self.secrets.get(self.cfg.token_env):
            out["CLOUDFLARE_API_TOKEN"] = token
        if account := self.secrets.get(self.cfg.account_env):
            out["CLOUDFLARE_ACCOUNT_ID"] = account
        return out

    def _api(self, method: str, path: str) -> tuple[int, Any]:
        token = self.secrets.get(self.cfg.token_env) or ""
        return self.http(method, f"{API}{path}", {"Authorization": f"Bearer {token}"})

    @property
    def account(self) -> str:
        return (self.secrets.get(self.cfg.account_env) or "").strip()

    # ----------------------------------------------------------------- requirements
    def requirements(self) -> list[Requirement]:
        perm = "Workers Scripts: Edit" if self.workers else "Cloudflare Pages: Edit"
        return [
            Requirement(
                key="cloudflare.account",
                owner="founder",
                title="Criar a conta na Cloudflare",
                why="O site fica na sua conta da Cloudflare, que tem um plano gratuito.",
                steps=(
                    "Abra o painel da Cloudflare e crie a conta, ou entre na que você já tem.",
                    "No painel, copie o Account ID, que aparece na coluna da direita da página "
                    "inicial da conta, e cole aqui.",
                ),
                links=(Link("Painel da Cloudflare", "https://dash.cloudflare.com/"),),
                key_env=self.cfg.account_env,
                key_label="Account ID",
            ),
            Requirement(
                key="cloudflare.token",
                owner="founder",
                title="Dar à fábrica uma chave só para publicar",
                why=(
                    "Com ela a fábrica publica a versão de teste sozinha; a chave só serve para "
                    "publicar este produto e fica guardada no seu computador, longe dos modelos."
                ),
                steps=(
                    "Abra a página de tokens da sua conta e crie um token personalizado.",
                    f"Dê o nome loompa-{self.slug or 'deploy'}.",
                    f"Permissões: Account, {perm}; e, se quiser que a fábrica acompanhe a conta, "
                    "Account, Billing: Read.",
                    "Em recursos da conta, escolha só a sua conta.",
                    "Crie, copie o token e cole aqui (ele aparece uma vez só).",
                ),
                links=(Link("Tokens da API", "https://dash.cloudflare.com/profile/api-tokens"),),
                key_env=self.cfg.token_env,
                key_label="Token da API",
            ),
            Requirement(
                key="cloudflare.budget",
                owner="founder",
                title="Ligar o aviso de cobrança na Cloudflare",
                why=(
                    "O aviso manda um e-mail se o uso pago começar a crescer, mesmo com a fábrica "
                    "desligada."
                ),
                steps=(
                    "Abra a página de notificações da conta.",
                    "Adicione a notificação de cobrança por uso (Usage Based Billing)"
                    + (
                        f" com limite de US$ {self.cfg.budget_usd_month:.0f}"
                        if self.cfg.budget_usd_month
                        else ""
                    )
                    + ".",
                    "Volte aqui e confirme.",
                ),
                links=(
                    Link("Notificações", "https://dash.cloudflare.com/?to=/:account/notifications"),
                ),
                manual=True,
            ),
            Requirement(
                key="cloudflare.files",
                owner="factory",
                title=(
                    "Conferir a configuração do Wrangler que o produto já tem, sem reescrevê-la, "
                    "e o comando de build que ela usa"
                ),
            )
            if self.existing()
            else Requirement(
                key="cloudflare.files",
                owner="factory",
                title=(
                    "Arquivo de configuração do Wrangler para o Worker e o script de build"
                    if self.workers
                    else "Comando de build que gera a pasta publicada "
                    f"({self.cfg.output_dir}) e, se o produto tiver funções, a pasta functions"
                ),
            ),
        ]

    def verify(self, key: str) -> Check:
        if key == "cloudflare.account":
            if not self.account:
                return Check(False, "O Account ID ainda não foi colado.")
            if not ACCOUNT_ID.match(self.account):
                return Check(False, "O Account ID tem 32 letras e números; confira a cópia.")
            return Check(True)
        if key == "cloudflare.token":
            if not self.secrets.get(self.cfg.token_env):
                return Check(False, "O token ainda não foi colado.")
            code, data = self._api("GET", "/user/tokens/verify")
            status = ((data or {}).get("result") or {}).get("status") if code == 200 else None
            if status != "active":
                return Check(False, "A Cloudflare não aceitou o token: crie de novo e cole.")
            if self.account:
                code, _ = self._api("GET", f"/accounts/{self.account}")
                if code != 200:
                    return Check(
                        False, "O token não abre esta conta: confira os recursos da conta."
                    )
            return Check(True)
        if key == "cloudflare.budget":
            return Check(True)  # manual: the founder confirmed it
        raise KeyError(key)

    # ------------------------------------------------------------------------ writes
    def deploy(self, env: Env, sha: str, *, artefact: Path | None = None) -> Release:
        if env != "staging":
            raise PlatformError("production is only reached by promote()")
        if self.workers:
            res = self.must(
                [
                    *self.cli(),
                    "versions",
                    "upload",
                    "--preview-alias",
                    STAGING_BRANCH,
                    "--tag",
                    sha[:12],
                    "--message",
                    f"staging {sha[:12]}",
                ]
            )
            text = res.out + "\n" + res.err
            version = UUID.search(text)
            urls = WORKERS_URL.findall(text)
            if not version:
                raise PlatformError(f"no version id in the upload output: {text[-300:]}")
            alias = next((u for u in urls if u.startswith(f"https://{STAGING_BRANCH}-")), "")
            return Release(
                env="staging",
                id=version.group(0),
                url=alias or (urls[0] if urls else ""),
                sha=sha,
            )
        folder = artefact or (self.root / self.cfg.output_dir)
        self._ensure_project()
        res = self.must(self._pages_deploy(folder, STAGING_BRANCH, sha))
        url = _first(PAGES_URL, res.out + "\n" + res.err)
        return Release(
            env="staging",
            id=_deployment_id(url),
            url=url,
            sha=sha,
            artefact=str(folder),
            extra={"alias": f"https://{STAGING_BRANCH}.{self.project}.pages.dev"},
        )

    def promote(self, release: Release) -> Release:
        if self.workers:
            self.must(
                [
                    *self.cli(),
                    "versions",
                    "deploy",
                    f"{release.id}@100%",
                    "-y",
                    "--message",
                    f"production {release.sha[:12]}",
                ]
            )
            return Release(
                env="production",
                id=release.id,
                url=self.status("production").url,
                sha=release.sha,
                extra={"from": release.id},
            )
        folder = Path(release.artefact)
        if not release.artefact or not folder.is_dir():
            raise PlatformError("the staging build folder is gone; deploy staging again")
        res = self.must(self._pages_deploy(folder, self.cfg.production_branch, release.sha))
        url = _first(PAGES_URL, res.out + "\n" + res.err)
        return Release(
            env="production",
            id=_deployment_id(url),
            url=f"https://{self.project}.pages.dev",
            sha=release.sha,
            artefact=release.artefact,
            extra={"from": release.id, "unique_url": url},
        )

    def rollback(self, to: Release) -> Release:
        if self.workers:
            self.must([*self.cli(), "rollback", to.id, "--message", f"rollback to {to.sha[:12]}"])
            return Release(
                env="production", id=to.id, url=to.url, sha=to.sha, extra={"rollback": True}
            )
        # the URL gives the short id; the API wants the deployment's full one
        full = next(
            (
                str(d["id"])
                for d in self.production_deployments()
                if str(d.get("id") or "").startswith(to.id)
            ),
            to.id,
        )
        code, data = self._api(
            "POST",
            f"/accounts/{self.account}/pages/projects/{self.project}/deployments/{full}/rollback",
        )
        if code != 200 or not (data or {}).get("success"):
            raise PlatformError(f"pages rollback failed ({code}): {str(data)[:300]}")
        return Release(
            env="production",
            id=to.id,
            url=to.url,
            sha=to.sha,
            artefact=to.artefact,
            extra={"rollback": True},
        )

    def _pages_deploy(self, folder: Path, branch: str, sha: str) -> list[str]:
        return [
            *self.cli(),
            "pages",
            "deploy",
            str(folder),
            "--project-name",
            self.project,
            "--branch",
            branch,
            "--commit-hash",
            sha,
            "--commit-dirty=true",
        ]

    def _ensure_project(self) -> None:
        """The Pages project is the factory's to create, with the token (a factory item)."""
        code, _ = self._api("GET", f"/accounts/{self.account}/pages/projects/{self.project}")
        if code == 200:
            return
        self.must(
            [
                *self.cli(),
                "pages",
                "project",
                "create",
                self.project,
                "--production-branch",
                self.cfg.production_branch,
            ],
            timeout=120,
        )

    # ------------------------------------------------------------------------- reads
    def status(self, env: Env) -> Status:
        if self.workers:
            res = self.run([*self.cli(), "deployments", "status", "--json"], timeout=120)
            if not res.ok:
                return Status(env=env, live=False, detail=res.tail(300))
            try:
                data = json_tail(res.out)
            except PlatformError as exc:
                return Status(env=env, live=False, detail=str(exc))
            versions = (data or {}).get("versions") if isinstance(data, dict) else None
            top = max(versions or [], key=lambda v: float(v.get("percentage") or 0), default={})
            return Status(
                env=env,
                live=bool(top),
                version=str(top.get("version_id") or top.get("id") or ""),
                url=f"https://{self.project}.workers.dev" if env == "production" else "",
            )
        code, data = self._api(
            "GET", f"/accounts/{self.account}/pages/projects/{self.project}/deployments"
        )
        if code != 200:
            return Status(env=env, live=False, detail=f"deployments list {code}")
        want = "production" if env == "production" else "preview"
        for d in (data or {}).get("result") or []:
            if d.get("environment") == want:
                return Status(
                    env=env, live=True, version=str(d.get("id") or ""), url=str(d.get("url") or "")
                )
        return Status(env=env, live=False, detail=f"no {want} deployment")

    def production_deployments(self) -> list[dict[str, Any]]:
        code, data = self._api(
            "GET", f"/accounts/{self.account}/pages/projects/{self.project}/deployments"
        )
        if code != 200:
            return []
        return [d for d in (data or {}).get("result") or [] if d.get("environment") == "production"]

    def costs(self, start: datetime, end: datetime) -> Costs:
        if not self.account:
            return Costs(known=False, reason="falta o Account ID da Cloudflare")
        q = f"?from={start.date().isoformat()}&to={end.date().isoformat()}"
        code, data = self._api("GET", f"/accounts/{self.account}/billable/usage{q}")
        rows = (data or {}).get("result") if code == 200 and isinstance(data, dict) else None
        if not isinstance(rows, list):
            return Costs(
                known=False,
                reason=(
                    "a Cloudflare não liberou a leitura do uso para esta chave; o aviso de "
                    "cobrança na Cloudflare avisa você se passar do valor"
                ),
            )
        lines: dict[str, float] = {}
        for r in rows:
            cost = r.get("BilledCost")
            if cost is None:
                continue
            name = str(r.get("x_ProductFamilyName") or r.get("ChargeDescription") or "outros")
            lines[name] = lines.get(name, 0.0) + float(cost or 0)
        return Costs(
            known=True,
            usd=round(sum(lines.values()), 4),
            start=start.isoformat(),
            end=end.isoformat(),
            lines=sorted(lines.items()),
        )

    def budget(self) -> Budget:
        return Budget(known=False, reason="o aviso de cobrança da Cloudflare é conferido por você")


def _first(pattern: re.Pattern[str], text: str) -> str:
    m = pattern.search(text)
    if not m:
        raise PlatformError(f"no deployment url in the output: {text[-300:]}")
    return m.group(0).rstrip(".,)")


def _deployment_id(url: str) -> str:
    """`https://1a2b3c4d.product.pages.dev` → `1a2b3c4d` (the deployment's short id)."""
    host = url.split("//", 1)[-1].split("/", 1)[0]
    return host.split(".", 1)[0]
