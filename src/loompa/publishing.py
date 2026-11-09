"""Publishing a product: staging by default, production by acceptance, periodic upkeep
(plan Phase 18, ADR-0044).

The flow, all in code; models only suggest a platform and group upkeep signals:

1. **Decision** (18.2). A meeting, the chat or the opening brainstorm records `publish` in its
   draft; on commit `decide()` writes it to the config. `undecided` asks the Architect for a
   suggestion and the founder chooses in the inbox. A catalogue platform files the **environment
   story** through the Product Owner's triage (ADR-0017).
2. **Founder steps** (18.3, 18.4). The adapter's `requirements()` splits into factory items (in
   the environment story) and founder items, sent one at a time as guided cards: why, numbered
   steps, links, a field whose value goes straight to the secrets file and a "pronto, verificar"
   button that runs `verify()`. Only publishing waits for them; the sprint goes on.
3. **Staging** (18.5). Every merge marks the base as due; when the founder steps are verified,
   the scheduler builds, deploys to staging and checks the staging address (smoke and
   screenshots, ADR-0030). A passing check asks the founder about production.
4. **Production** (18.6). Only an accepted release is promoted (`PublishRefused` otherwise): the
   same artefact staging checked, no rebuild. Data migrations need their own acceptance. A
   production check that got worse proposes a rollback.
5. **Upkeep** (18.7) and **hosting cost** (18.8): when the line starts and the last check is older
   than `upkeep.every_days`, and right after each deploy. Signals go to the register and through
   the Product Owner's triage to the backlog; a severe one also reaches the founder. The bill is
   read with the adapter's `costs()` and compared with the hosting budget.
"""

from __future__ import annotations

import asyncio
import calendar
import hashlib
import json
import logging
import re
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

from loompa import cuts
from loompa.comms import FounderAnswer, FounderMessage, MessageKind, Option
from loompa.config.secrets import hub_home
from loompa.config.settings import store_key
from loompa.platforms import (
    CATALOGUE,
    STRENGTHS,
    Check,
    Platform,
    PlatformError,
    Release,
    Requirement,
    make_platform,
)

if TYPE_CHECKING:
    from loompa.engine.context import EngineContext

log = logging.getLogger("loompa.publishing")

KV = "publish"
SENDER = "Deployer Loompa"
REF_STEP = "publish:step:"  # + requirement key
REF_PLATFORM = "publish:platform"
REF_PROMOTE = "publish:promote:"  # + staging release id
REF_MIGRATION = "publish:migration:"  # + release id + "|" + migration key
REF_ROLLBACK = "publish:rollback:"  # + production release id to go back to
REF_RECIPE = "publish:recipe:"  # + recipe name + "|" + the first 16 hex of its hash
ENV_LABEL = {"staging": "versão de teste", "production": "versão no ar"}
CHOICES = ("local", "undecided", *CATALOGUE)
SLOW_S = 4.0  # an address slower than this to answer is a warning in the upkeep
UPKEEP_EPIC = "manutenção"
ACTIONS_ONLY = ("verify", "publish", "later", "apply", "skip", "rollback", "keep")


class PublishError(ValueError):
    """Something the founder asked that cannot be done (pt-BR message)."""


class PublishRefused(PermissionError):
    """Production without a recorded acceptance: authority in code (ADR-0044 §5)."""


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(dt: datetime | None = None) -> str:
    return (dt or _now()).isoformat(timespec="seconds")


def _parse(value: str) -> datetime | None:
    try:
        dt = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


class Publisher:
    """The factory's publishing state and actions. Cheap to build; state lives in the store."""

    def __init__(self, ctx: EngineContext, *, platform: Platform | None = None):
        self.ctx = ctx
        self._platform = platform

    # ------------------------------------------------------------------ state
    @property
    def cfg(self):  # noqa: ANN201 - PublishConfig
        return self.ctx.config.publish

    @property
    def active(self) -> bool:
        return self.cfg.platform in CATALOGUE or self.recipe_state(self.cfg.platform) is not None

    @property
    def learned(self) -> bool:
        """The platform is a learned recipe, not a built-in adapter (ADR-0046 §3)."""
        return self.cfg.platform not in CATALOGUE and self.active

    def recipe_state(self, name: str) -> dict[str, Any] | None:
        """The founder's approval of a recipe: `{"hash", "approved_at", "proven"}`."""
        return (self.load().get("recipes") or {}).get(name)

    def adapter(self) -> Platform:
        if self._platform is not None:
            return self._platform
        if not self.active:
            raise PublishError("o produto ainda não tem onde ser publicado")
        name = "fake" if self.ctx.dry_run else self.cfg.platform
        approved = (self.recipe_state(self.cfg.platform) or {}).get("hash", "")
        return make_platform(
            name, self.cfg, self.ctx.root, self.ctx.secrets, slug=self.ctx.slug, approved=approved
        )

    def load(self) -> dict[str, Any]:
        raw = self.ctx.store.get(KV)
        try:
            data = json.loads(raw) if raw else {}
        except ValueError:
            data = {}
        data.setdefault("releases", [])
        data.setdefault("steps", {})
        return data

    def save(self, data: dict[str, Any]) -> None:
        self.ctx.store.set(KV, json.dumps(data, ensure_ascii=False))

    def releases(self, env: str | None = None) -> list[dict[str, Any]]:
        rels = self.load()["releases"]
        return [r for r in rels if env is None or r["env"] == env]

    def current(self, env: str) -> dict[str, Any] | None:
        live = [r for r in self.releases(env) if r.get("status") in ("staged", "live")]
        return live[-1] if live else None

    def _release(self, data: dict[str, Any], release_id: str, env: str) -> dict[str, Any] | None:
        return next(
            (r for r in reversed(data["releases"]) if r["id"] == release_id and r["env"] == env),
            None,
        )

    # ------------------------------------------------------- 18.2 the decision
    async def decide(
        self, platform: str, *, reason: str = "", budget: float | None = None, where: str = ""
    ) -> dict[str, Any]:
        """The founder's decision, from a conversation's commit, the inbox or `loompa init`."""
        platform = (platform or "").strip().lower()
        if platform not in CHOICES and self.recipe_state(platform) is None:
            # a platform the factory does not know yet: an adoption study (ADR-0046), not a no
            from loompa.adoption import Adopter

            item = await Adopter(self.ctx).start(
                platform, area="hosting", why=reason or "publicar o produto", where=where
            )
            return {"platform": platform, "adoption": item["id"], "at": _iso(), "where": where}
        before = self.cfg.platform
        self.cfg.platform = platform  # type: ignore[assignment]
        if budget is not None and budget >= 0:
            self.cfg.budget_usd_month = float(budget)
        self.ctx.factory.save()
        data = self.load()
        data["decided"] = {"platform": platform, "at": _iso(), "where": where, "reason": reason}
        self.save(data)
        self.ctx.emit("publish.decided", platform=platform, before=before, where=where)
        data = self.load()
        if platform == "undecided":
            await self.ask_platform()
        elif platform not in CATALOGUE:
            # a learned recipe: the adoption epic already planned and installed it
            data["story_platform"] = platform
            self.save(data)
            self.send_next_step()
        elif platform in CATALOGUE:
            from loompa.conversations import ConversationError

            try:
                await self.file_environment_story()
            except ConversationError as exc:  # e.g. the opening brainstorm is still owed
                self.ctx.emit("publish.story_deferred", reason=str(exc)[:200])
            self.send_next_step()
        return data["decided"]

    def decision_owed(self) -> bool:
        """The config names a platform the flow never started for (`loompa init --publish`, or
        the config edited by hand): the next line start files its story and sends the steps."""
        decided = self.load().get("decided") or {}
        wants = self.active or self.cfg.platform == "undecided"
        return wants and decided.get("platform") != self.cfg.platform

    def story_owed(self) -> bool:
        """The environment story could not be filed when the decision came (a new product whose
        opening brainstorm was still owed): it is filed once the Product Owner's door is open."""
        from loompa.kickoff import needs_kickoff

        data = self.load()
        return (
            self.active
            and (data.get("decided") or {}).get("platform") == self.cfg.platform
            and data.get("story_platform") != self.cfg.platform
            and not needs_kickoff(self.ctx)
        )

    async def decide_owed(self) -> dict[str, Any]:
        return await self.decide(self.cfg.platform, where="config")

    async def ask_platform(self) -> FounderMessage:
        """`undecided`: the Architect suggests, the founder chooses (ADR-0044 §1)."""
        from loompa.agents.architect import ArchitectAgent

        pending = self._pending(REF_PLATFORM)
        if pending is not None:
            return pending
        product = self._product_brief()
        if self.ctx.dry_run:
            hint = {"platform": "cloudflare", "reason": "Simulação: sem análise real."}
        else:
            hint = await ArchitectAgent(self.ctx).suggest_platform(
                STRENGTHS, product, self.cfg.budget_usd_month
            )
        best = hint.get("platform", "")
        options = [
            Option(
                key=name,
                label=cls.label,
                description=STRENGTHS[name],
                recommended=name == best,
            )
            for name, cls in sorted(CATALOGUE.items(), key=lambda kv: kv[0] != best)
        ]
        options.append(Option(key="local", label="Deixar só no computador por enquanto"))
        return self.ctx.inbox(
            FounderMessage(
                factory=self.ctx.slug,
                kind=MessageKind.DECISION,
                sender="Architect Loompa",
                title="Onde publicar o produto?",
                context=(
                    "Você pediu para colocar o produto no ar. A fábrica sabe publicar nestas "
                    "plataformas; a escolha é sua."
                    + (f"\n\nSugestão: {hint['reason']}" if hint.get("reason") else "")
                ),
                impact=(
                    "Escolhida a plataforma, a fábrica prepara a publicação numa história e manda "
                    "aqui, um a um, os passos que só você pode fazer (conta, chave, cobrança)."
                ),
                options=options,
                allow_free_text=False,
                technical_ref=REF_PLATFORM,
            )
        )

    def _product_brief(self) -> str:
        from loompa.company import company_dir

        parts = []
        folder = company_dir(self.ctx.factory.paths.loompa)
        for name in ("product.md", "produto.md", "vision.md"):
            f = folder / name
            if f.is_file():
                parts.append(cuts.cut(f.read_text(encoding="utf-8"), 2500))
        constitution = self.ctx.factory.paths.loompa / "constitution.md"
        if not parts and constitution.is_file():
            parts.append(cuts.cut(constitution.read_text(encoding="utf-8"), 2500, what="the constitution"))
        return "\n\n".join(parts)

    # ---------------------------------------------- 18.3 the environment story
    async def file_environment_story(self) -> str | None:
        """The environment story goes through the Product Owner's door like any request."""
        from loompa.agents.conversation import Conversations

        data = self.load()
        if data.get("story_platform") == self.cfg.platform and data.get("story_id"):
            return str(data["story_id"])
        adapter = self.adapter()
        factory_items = [r.title for r in adapter.requirements() if r.owner == "factory"]
        founder_items = [r.title for r in adapter.requirements() if r.owner == "founder"]
        label = CATALOGUE[self.cfg.platform].label
        budget = (
            f" O orçamento da hospedagem é de US$ {self.cfg.budget_usd_month:.0f} por mês."
            if self.cfg.budget_usd_month
            else ""
        )
        description = (
            f"Preparar o produto para ser publicado no {label}, com uma versão de teste e uma "
            f"versão no ar.{budget}\n\n"
            "O que a fábrica faz nesta história:\n"
            + "\n".join(f"• {t}" for t in factory_items)
            + "\n\nO build gera a pasta publicada sem depender de nada instalado à mão, e um "
            "teste confere que o comando de build termina e gera a página inicial.\n\n"
            "Fora desta história: a primeira publicação na versão de teste é feita pela fábrica "
            "depois do merge, e os passos que só o fundador pode fazer chegam na Caixa de "
            "Entrada:\n" + "\n".join(f"• {t}" for t in founder_items)
        )
        out = await Conversations(self.ctx).quick_story(
            f"Preparar a publicação no {label}", description, 2
        )
        data = self.load()
        data["story_platform"] = self.cfg.platform
        data["story_id"] = out.story_id or ""
        self.save(data)
        self.ctx.emit("publish.story", story_id=out.story_id, platform=self.cfg.platform)
        return out.story_id

    # ------------------------------------------------------ 18.4 guided cards
    def requirements(self) -> list[Requirement]:
        return self.adapter().requirements() if self.active else []

    def founder_steps(self) -> list[Requirement]:
        return [r for r in self.requirements() if r.owner == "founder"]

    def ready(self) -> bool:
        steps = self.load()["steps"]
        return self.active and all(steps.get(r.key, {}).get("ok") for r in self.founder_steps())

    def _pending(self, ref: str) -> FounderMessage | None:
        for m in self.ctx.store.list_messages(self.ctx.slug, "pending"):
            if m.technical_ref == ref:
                return m
        return None

    def send_next_step(self, *, missing: str = "") -> FounderMessage | None:
        """The first founder step not verified yet, as a guided card (one at a time: a later
        step's links use what an earlier one gave, such as the project id)."""
        if not self.active:
            return None
        steps = self.load()["steps"]
        for req in self.founder_steps():
            if steps.get(req.key, {}).get("ok"):
                continue
            pending = self._pending(REF_STEP + req.key)
            if pending is not None:
                if missing and pending.guide is not None:
                    pending.guide["missing"] = missing
                    self.ctx.store.put_message(pending)
                return pending
            return self.ctx.inbox(self._card(req, missing))
        return None

    def _card(self, req: Requirement, missing: str = "") -> FounderMessage:
        steps = "\n".join(f"{i}. {s}" for i, s in enumerate(req.steps, 1))
        verify = "Pronto, já fiz" if req.manual else "Pronto, verificar"
        return FounderMessage(
            factory=self.ctx.slug,
            kind=MessageKind.DECISION,
            sender=SENDER,
            title=req.title,
            context=f"{req.why}\n\n{steps}".strip(),
            impact="Só a publicação espera este passo; o resto do sprint segue normalmente.",
            options=[Option(key="verify", label=verify, recommended=True)],
            allow_free_text=False,
            technical_ref=REF_STEP + req.key,
            guide={
                "step": req.key,
                "links": [{"label": link.label, "url": link.url} for link in req.links],
                "field": req.key_label if req.key_env else "",
                "kind": req.key_kind,
                "manual": req.manual,
                "missing": missing,
            },
        )

    def save_value(self, key: str, value: str) -> None:
        """What the founder pasted into a guided card's field, straight to where it belongs:
        the secrets file (a credentials file outside the repository for a JSON key) or, for a
        name such as the project id, the config. Never logged, never shown to a model."""
        req = self.adapter().guide(key)
        value = (value or "").strip()
        if not req.key_env or not value:
            raise PublishError("este passo não tem campo para colar")
        if req.key_env.startswith("config:"):
            field = req.key_env.removeprefix("config:publish.")
            if not re.fullmatch(r"[A-Za-z0-9._:-]{1,120}", value):
                raise PublishError("o valor tem caracteres que não cabem num identificador")
            setattr(self.cfg, field, value)
            self.ctx.factory.save()
        elif req.key_kind == "json":
            try:
                json.loads(value)
            except ValueError:
                raise PublishError("o conteúdo colado não é o arquivo da chave inteiro") from None
            folder = hub_home() / "credentials"
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / f"{self.ctx.slug}-{key.replace('.', '-')}.json"
            path.write_text(value, encoding="utf-8")
            path.chmod(0o600)
            store_key(self.ctx.root, req.key_env, str(path), scope="factory")
            self.ctx.reload_secrets()
        else:
            store_key(self.ctx.root, req.key_env, value, scope="factory")
            self.ctx.reload_secrets()
        self.ctx.emit("publish.value_saved", step=key)  # never the value

    def verify_step(self, key: str) -> Check:
        """The card's "pronto, verificar": code checks it now and says what is still missing."""
        req = self.adapter().guide(key)
        try:
            check = Check(True) if req.manual else self.adapter().verify(key)
        except PlatformError as exc:
            log.warning("verify %s: %s", key, exc)
            check = Check(False, "Não consegui conferir agora; tente de novo em alguns minutos.")
        data = self.load()
        data["steps"][key] = {"ok": check.ok, "at": _iso(), "missing": check.missing}
        self.save(data)
        self.ctx.emit("publish.step_checked", step=key, ok=check.ok)
        pending = self._pending(REF_STEP + key)
        if check.ok:
            if pending is not None:
                self.ctx.store.answer_message(pending.id, FounderAnswer(option_key="verify"))
                self.ctx.emit("inbox.answered", message_id=pending.id, option="verify")
            if self.send_next_step() is None and self.ready():
                self.ctx.emit("publish.ready", platform=self.cfg.platform)
        else:
            self.send_next_step(missing=check.missing)
        return check

    # ---------------------------------------------------------- 18.5 staging
    def note_merge(self, sha: str) -> None:
        """Called on every merge into the base: a recipe that arrived or changed goes to the
        founder, and a published product's base is due on staging."""
        self.scan_recipes()
        if not self.active or not sha:
            return
        data = self.load()
        data["staging_due"] = sha
        self.save(data)

    def staging_due(self) -> bool:
        data = self.load()
        sha = data.get("staging_due") or ""
        return bool(self.active and sha and sha != data.get("failed_sha"))

    def upkeep_due(self) -> bool:
        if not self.active or not self.ready() or not self.releases():
            return False
        every = self.ctx.config.upkeep.every_days
        last = _parse(self.load().get("last_upkeep", ""))
        return bool(every) and (last is None or _now() - last >= timedelta(days=every))

    async def deploy_staging(self) -> dict[str, Any] | None:
        data = self.load()
        sha = data.get("staging_due") or ""
        if not sha:
            return None
        if not self.ready():
            self.send_next_step()
            return None
        adapter = self.adapter()
        self.ctx.emit("publish.deploying", env="staging", sha=sha, agent=SENDER)
        try:
            artefact = await asyncio.to_thread(self._build, adapter, sha)
            rel = await asyncio.to_thread(adapter.deploy, "staging", sha, artefact=artefact)
        except PlatformError as exc:
            data = self.load()
            data["failed_sha"] = sha
            self.save(data)
            await self._deploy_failed("staging", str(exc))
            return None
        check = await self.check(rel)
        record = rel.as_dict() | {"status": "staged", "check": check}
        data = self.load()
        for r in data["releases"]:
            if r["env"] == "staging" and r.get("status") == "staged":
                r["status"] = "superseded"
        data["releases"].append(record)
        if data.get("staging_due") == sha:
            data["staging_due"] = ""
        self.save(data)
        self.ctx.emit(
            "publish.deployed", env="staging", release=rel.id, ok=check["ok"], agent=SENDER
        )
        if check["ok"] and self.learned and not self.ctx.dry_run:
            self._prove(record)
        if check["ok"]:
            self._ask_promotion(record)
        else:
            await self._file_signals(
                [
                    {
                        "source": "deploy",
                        "severity": "error",
                        "message": "the staging check failed: " + "; ".join(check["problems"]),
                    }
                ]
            )
        await self.upkeep(reason="after_deploy")
        return record

    def _build(self, adapter: Platform, sha: str) -> Path | None:
        """Build in the repository and keep the built folder beside the release: production
        uploads that same folder (Cloudflare Pages) or clones the same version (Firebase)."""
        if not adapter.builds_static():
            return None
        cmd = self.cfg.build_command.strip()
        if cmd:
            from loompa.previews import Previews

            # the founder's server on the main checkout stops while it builds (ADR-0047)
            with Previews(self.ctx).main_busy("build"):
                res = adapter.runner(["sh", "-c", cmd], self.ctx.root, {}, 900.0)
            if not res.ok:
                raise PlatformError(f"build `{cmd}` exited {res.code}: {res.tail()}")
        built = self.ctx.root / self.cfg.output_dir
        if not built.is_dir():
            raise PlatformError(f"the build left no {self.cfg.output_dir}/ folder")
        keep = self.ctx.factory.paths.loompa / "publish" / "artefacts" / sha[:12]
        if keep.exists():
            shutil.rmtree(keep)
        shutil.copytree(built, keep)
        return keep

    async def check(self, rel: Release) -> dict[str, Any]:
        """The post-deploy check: the address answers, then the smoke and screenshots of
        ADR-0030 against it. The simulated platform has no real address to load."""
        if self.ctx.dry_run or not rel.url:
            return {"ok": True, "problems": [], "at": _iso(), "shots": []}
        from loompa.smoke import smoke_url

        url = rel.url.rstrip("/") + "/" + self.cfg.check_path.lstrip("/")
        shots = self.ctx.factory.paths.loompa / "publish" / "shots" / f"{rel.env}-{rel.id[:16]}"
        shots.mkdir(parents=True, exist_ok=True)
        try:
            res = await smoke_url(url, shots_dir=shots)
        except Exception as exc:  # noqa: BLE001 - a check that breaks is a failed check
            return {"ok": False, "problems": [f"check crashed: {exc}"], "at": _iso(), "shots": []}
        return {
            "ok": res.ok,
            "problems": res.problems[:8],
            "at": _iso(),
            "shots": [
                str((shots / s).relative_to(self.ctx.factory.paths.loompa)) for s in res.shots
            ],
        }

    def _ask_promotion(self, record: dict[str, Any]) -> FounderMessage:
        for m in self.ctx.store.list_messages(self.ctx.slug, "pending"):
            if (m.technical_ref or "").startswith(REF_PROMOTE):
                self.ctx.store.withdraw_message(m.id)  # a newer staging replaces it
        when = record["at"][:16].replace("T", " às ")
        return self.ctx.inbox(
            FounderMessage(
                factory=self.ctx.slug,
                kind=MessageKind.DECISION,
                sender=SENDER,
                title="Versão nova no ar em teste: publicar?",
                context=(
                    f"A versão de {when} está publicada no endereço de teste e passou na "
                    "conferência: a página abriu e as imagens foram tiradas no computador e no "
                    "celular."
                ),
                impact=(
                    "Publicar põe exatamente esta versão no endereço dos seus clientes, sem "
                    "refazer nada. Se a conferência depois piorar, a fábrica propõe voltar."
                ),
                options=[
                    Option(key="publish", label="Publicar para os clientes", recommended=True),
                    Option(key="later", label="Ainda não"),
                ],
                images=[],
                allow_free_text=False,
                technical_ref=REF_PROMOTE + record["id"],
                guide={
                    "step": "",
                    "links": [{"label": "Abrir a versão de teste", "url": record["url"]}],
                    "field": "",
                    "kind": "text",
                    "manual": False,
                    "missing": "",
                },
            )
        )

    # -------------------------------------------------------- 18.6 production
    def accept(self, release_id: str, *, by: str = "founder") -> None:
        data = self.load()
        rel = self._release(data, release_id, "staging")
        if rel is None:
            raise PublishError("esta versão de teste não existe mais")
        rel["accepted"] = {"at": _iso(), "by": by}
        self.save(data)
        self.ctx.emit("publish.accepted", release=release_id)

    async def promote(self, release_id: str) -> dict[str, Any] | None:
        data = self.load()
        rel = self._release(data, release_id, "staging")
        if rel is None:
            raise PublishError("esta versão de teste não existe mais")
        if not rel.get("accepted"):
            raise PublishRefused(f"release {release_id} has no recorded acceptance")
        state = self.recipe_state(self.cfg.platform) if self.learned else None
        if state is not None and not state.get("proven"):
            raise PublishRefused(f"recipe {self.cfg.platform} has not passed a staging rehearsal")
        adapter = self.adapter()
        prod = self.current("production")
        if waiting := self._migrations(adapter, rel, prod):
            self.ctx.emit("publish.migrations_waiting", release=release_id, keys=waiting)
            return None
        self.ctx.emit("publish.deploying", env="production", release=release_id, agent=SENDER)
        try:
            out = await asyncio.to_thread(adapter.promote, Release.from_dict(rel))
        except PlatformError as exc:
            await self._deploy_failed("production", str(exc))
            return None
        check = await self.check(out)
        record = out.as_dict() | {"status": "live", "check": check, "accepted": rel["accepted"]}
        data = self.load()
        for r in data["releases"]:
            if r["env"] == "production" and r.get("status") == "live":
                r["status"] = "superseded"
        data["releases"].append(record)
        self.save(data)
        self.ctx.emit(
            "publish.deployed", env="production", release=out.id, ok=check["ok"], agent=SENDER
        )
        if not check["ok"] and prod is not None and prod.get("check", {}).get("ok"):
            self._ask_rollback(prod, check["problems"])
        else:
            self.ctx.inbox(
                FounderMessage(
                    factory=self.ctx.slug,
                    kind=MessageKind.INFO,
                    sender=SENDER,
                    title="Versão nova publicada para os clientes",
                    context=(
                        "A versão aprovada está no ar."
                        + (
                            ""
                            if check["ok"]
                            else " A conferência no endereço público acusou "
                            "um problema; ele entrou no backlog."
                        )
                    ),
                    allow_free_text=False,
                    guide={
                        "step": "",
                        "links": [{"label": "Abrir o produto", "url": out.url}],
                        "field": "",
                        "kind": "text",
                        "manual": False,
                        "missing": "",
                    },
                )
            )
            if not check["ok"]:
                await self._file_signals(
                    [
                        {
                            "source": "deploy",
                            "severity": "error",
                            "message": "the production check failed: "
                            + "; ".join(check["problems"]),
                        }
                    ]
                )
        await self.upkeep(reason="after_deploy")
        return record

    def _migrations(
        self, adapter: Platform, rel: dict[str, Any], prod: dict[str, Any] | None
    ) -> list[str]:
        """Data migrations since the last production release: each one waits for its own
        acceptance (`rel["migrations"]`: key -> applied | skipped | waiting)."""
        changed = self._changed(prod.get("sha", "") if prod else "", rel.get("sha", ""))
        found = adapter.migrations(changed)
        if not found:
            return []
        data = self.load()
        r = self._release(data, rel["id"], "staging") or rel
        state = r.setdefault("migrations", {})
        waiting = []
        for m in found:
            if state.get(m.key) in ("applied", "skipped"):
                continue
            waiting.append(m.key)
            if state.get(m.key) != "waiting":
                state[m.key] = "waiting"
                self.ctx.inbox(
                    FounderMessage(
                        factory=self.ctx.slug,
                        kind=MessageKind.DECISION,
                        sender=SENDER,
                        title=f"Mudança nos dados: {m.title}",
                        context=(
                            f"A versão aprovada muda as {m.title} do produto no ar. Uma "
                            "mudança assim nem sempre pode ser desfeita, por isso ela tem um "
                            "aceite só dela, antes da publicação."
                        ),
                        impact=(
                            "Aplicar e publicar segue com a versão nova. Sem aplicar, a versão "
                            "é publicada com as regras de hoje e a mudança volta para o backlog."
                        ),
                        options=[
                            Option(key="apply", label="Aplicar e publicar", recommended=True),
                            Option(key="skip", label="Publicar sem esta mudança"),
                        ],
                        allow_free_text=False,
                        technical_ref=f"{REF_MIGRATION}{rel['id']}|{m.key}",
                    )
                )
        self.save(data)
        return waiting

    def _changed(self, before: str, after: str) -> list[str]:
        if not after:
            return []
        try:
            if before:
                out = self.ctx.worktrees.git("diff", "--name-only", before, after)
            else:
                out = self.ctx.worktrees.git("ls-tree", "-r", "--name-only", after)
        except Exception:  # noqa: BLE001 - unknown history: no migration is assumed applied
            return []
        return [line for line in out.splitlines() if line.strip()]

    async def answer_migration(self, release_id: str, key: str, choice: str) -> None:
        adapter = self.adapter()
        data = self.load()
        rel = self._release(data, release_id, "staging")
        if rel is None:
            return
        state = rel.setdefault("migrations", {})
        if choice == "apply":
            mig = next(
                (
                    m
                    for m in adapter.migrations(
                        [
                            *self._changed(
                                (self.current("production") or {}).get("sha", ""),
                                rel.get("sha", ""),
                            )
                        ]
                    )
                    if m.key == key
                ),
                None,
            )
            if mig is not None:
                try:
                    await asyncio.to_thread(adapter.apply_migration, mig)
                except PlatformError as exc:
                    await self._deploy_failed("production", str(exc))
                    return
            state[key] = "applied"
        else:
            state[key] = "skipped"
        self.save(data)
        self.ctx.emit("publish.migration", release=release_id, key=key, choice=choice)
        if all(v in ("applied", "skipped") for v in state.values()):
            await self.promote(release_id)

    def _ask_rollback(self, previous: dict[str, Any], problems: list[str]) -> FounderMessage:
        return self.ctx.inbox(
            FounderMessage(
                factory=self.ctx.slug,
                kind=MessageKind.DECISION,
                sender=SENDER,
                title="A versão nova piorou no ar: voltar?",
                context=(
                    "Depois de publicar, a conferência no endereço dos clientes falhou, e a "
                    "versão anterior passava nela. O problema entrou no backlog."
                ),
                impact="Voltar põe de novo no ar a versão anterior, que funcionava.",
                options=[
                    Option(key="rollback", label="Voltar à versão anterior", recommended=True),
                    Option(key="keep", label="Manter a versão nova"),
                ],
                allow_free_text=False,
                technical_ref=REF_ROLLBACK + previous["id"],
            )
        )

    async def rollback(self, release_id: str) -> dict[str, Any] | None:
        data = self.load()
        prev = self._release(data, release_id, "production")
        if prev is None:
            raise PublishError("a versão anterior não está mais registrada")
        try:
            out = await asyncio.to_thread(self.adapter().rollback, Release.from_dict(prev))
        except PlatformError as exc:
            await self._deploy_failed("production", str(exc))
            return None
        data = self.load()
        for r in data["releases"]:
            if r["env"] == "production" and r.get("status") == "live":
                r["status"] = "rolled_back"
        record = out.as_dict() | {"status": "live", "check": await self.check(out)}
        data["releases"].append(record)
        self.save(data)
        self.ctx.emit("publish.rolled_back", release=release_id, agent=SENDER)
        return record

    async def _deploy_failed(self, env: str, technical: str) -> None:
        log.warning("deploy %s failed: %s", env, technical)
        self.ctx.emit("publish.failed", env=env, error=technical[:300], agent=SENDER)
        await self._file_signals(
            [
                {
                    "source": "deploy",
                    "severity": "error",
                    "message": f"the {env} deploy failed: {technical[:600]}",
                }
            ]
        )
        self.ctx.inbox(
            FounderMessage(
                factory=self.ctx.slug,
                kind=MessageKind.INFO,
                sender=SENDER,
                title=f"A publicação da {ENV_LABEL.get(env, env)} falhou",
                context=(
                    "A fábrica tentou publicar e o provedor recusou. A correção entrou no "
                    "backlog e a versão que estava no ar continua como estava."
                ),
                allow_free_text=False,
            )
        )

    # ------------------------------------------------- 19.4 learned recipes
    def scan_recipes(self) -> list[str]:
        """Recipes in the repository whose text the founder has not approved: one approval card
        each (a broken one is a card for the backlog instead). Returns the names asked about."""
        from loompa.platforms.recipe import RecipeError, load_recipe, recipes_in

        asked = []
        for name in recipes_in(self.ctx.root):
            try:
                recipe = load_recipe(self.ctx.root, name)
            except RecipeError as exc:
                key = f"recipe-invalid:{name}"
                data = self.load()
                if data.get(key) == str(exc):
                    continue
                data[key] = str(exc)
                self.save(data)
                from loompa.agents.product_owner import ProductOwnerAgent

                ProductOwnerAgent(self.ctx).add_item(
                    f"Corrigir a receita de operação {name}",
                    "A receita não passou na conferência da fábrica e não pode ser usada até ser "
                    f"corrigida.\n\nO que a conferência apontou:\n{exc}",
                    epic=f"Adotar {name}",
                    priority=200,
                    origin="upkeep",
                    kind="bugfix",
                )
                continue
            state = self.recipe_state(name) or {}
            if state.get("hash") == recipe.digest:
                continue
            ref = f"{REF_RECIPE}{name}|{recipe.digest[:16]}"
            if self._pending(ref) is not None:
                continue
            for m in self.ctx.store.list_messages(self.ctx.slug, "pending"):
                if (m.technical_ref or "").startswith(f"{REF_RECIPE}{name}|"):
                    self.ctx.store.withdraw_message(m.id)  # an older text of the same recipe
            self.ctx.inbox(self._recipe_card(recipe, ref, edited=bool(state)))
            asked.append(name)
        return asked

    def _recipe_card(self, recipe: Any, ref: str, *, edited: bool) -> FounderMessage:
        steps = "\n".join(f"• {line}" for line in recipe.plain())
        founder = "\n".join(f"• {st['title']}" for st in recipe.steps) or "• nenhum"
        return FounderMessage(
            factory=self.ctx.slug,
            kind=MessageKind.DECISION,
            sender=SENDER,
            title=f"Aprovar a receita de publicação: {recipe.label}"[:60],
            context=(
                ("A receita mudou desde a sua aprovação. " if edited else "")
                + f"É assim que a fábrica vai publicar o produto em {recipe.label}:\n{steps}"
                + f"\n\nO que fica com você:\n{founder}"
                + f"\n\nProgramas que ela pode rodar: {', '.join(recipe.binaries)}. Nada "
                "além disso roda, e as chaves só chegam a esses programas."
            ),
            impact=(
                "Aprovada, ela é ensaiada na versão de teste antes de valer para os clientes. "
                "Se o texto mudar depois, ela volta para a sua aprovação."
            ),
            options=[
                Option(key="approve", label="Aprovar a receita", recommended=True),
                Option(key="adjust", label="Pedir ajustes", description="Escreva o que mudar."),
            ],
            allow_free_text=True,
            technical_ref=ref,
        )

    async def approve_recipe(self, name: str, digest: str) -> dict[str, Any]:
        from loompa.platforms.recipe import load_recipe

        recipe = load_recipe(self.ctx.root, name)
        if not recipe.digest.startswith(digest):
            raise PublishRefused(f"recipe {name} changed after the card was sent")
        data = self.load()
        data.setdefault("recipes", {})[name] = {
            "hash": recipe.digest,
            "approved_at": _iso(),
            "proven": False,
        }
        self.save(data)
        self.ctx.emit("publish.recipe_approved", recipe=name)
        if self.cfg.platform != name:
            await self.decide(name, where="recipe")
        else:
            self.send_next_step()
        return data["recipes"][name]

    def _prove(self, record: dict[str, Any]) -> None:
        """A staging deploy and its check passed with the approved recipe: it is proven."""
        from loompa.adoption import learn

        data = self.load()
        state = (data.get("recipes") or {}).get(self.cfg.platform)
        if state is None or state.get("proven"):
            return
        state["proven"] = True
        state["proven_at"] = _iso()
        state["proven_by"] = record["id"]
        self.save(data)
        self.ctx.emit("publish.recipe_proven", recipe=self.cfg.platform)
        learn(
            self.cfg.platform,
            "receita ensaiada",
            "A receita de operação publicou a versão de teste e passou na conferência.",
            factory=self.ctx.slug,
        )

    # ---------------------------------------------------------- answers
    def on_answer(self, msg: FounderMessage, answer: FounderAnswer) -> Any:
        """Route an inbox answer. Returns a coroutine for work that runs beside the reply
        (deploys and model calls), or None."""
        ref = msg.technical_ref or ""
        if not ref.startswith("publish:"):
            return None
        key = answer.option_key or ""
        if ref == REF_PLATFORM and key in CHOICES:
            return self.decide(key, where="inbox")
        if ref.startswith(REF_RECIPE):
            name, digest = ref.removeprefix(REF_RECIPE).split("|", 1)
            if key == "approve":
                return self.approve_recipe(name, digest)
            if answer.text or key == "adjust":
                from loompa.agents.product_owner import ProductOwnerAgent

                ProductOwnerAgent(self.ctx).add_item(
                    f"Ajustar a receita de operação {name}",
                    f"O fundador pediu ajustes na receita antes de aprová-la: {answer.text or ''}",
                    epic=f"Adotar {name}",
                    priority=150,
                    origin="founder",
                    kind="feature",
                )
            return None
        if ref.startswith(REF_STEP) and key == "verify":
            check = self.verify_step(ref.removeprefix(REF_STEP))
            if not check.ok:  # the card was answered by the click: a new one says what is missing
                self.send_next_step(missing=check.missing)
            return None
        if ref.startswith(REF_PROMOTE) and key == "publish":
            rid = ref.removeprefix(REF_PROMOTE)
            self.accept(rid)
            return self.promote(rid)
        if ref.startswith(REF_MIGRATION) and key in ("apply", "skip"):
            rid, mkey = ref.removeprefix(REF_MIGRATION).split("|", 1)
            return self.answer_migration(rid, mkey, key)
        if ref.startswith(REF_ROLLBACK) and key == "rollback":
            return self.rollback(ref.removeprefix(REF_ROLLBACK))
        return None

    # ----------------------------------------------------------- 18.7 upkeep
    async def upkeep(self, *, reason: str = "periodic") -> list[dict[str, Any]]:
        """Read status, logs and the bill; group the signals; file what needs doing."""
        if not self.active or not self.ready():
            return []
        adapter = self.adapter()
        data = self.load()
        since = _parse(data.get("last_upkeep", "")) or (_now() - timedelta(days=7))
        signals: list[dict[str, str]] = []
        for env in ("staging", "production"):
            rel = self.current(env)
            if rel is None:
                continue
            try:
                st = await asyncio.to_thread(adapter.status, env)
                if not st.live:
                    signals.append(
                        {
                            "source": "status",
                            "severity": "error",
                            "message": f"{env} is not live: {st.detail}",
                        }
                    )
            except PlatformError as exc:
                signals.append(
                    {
                        "source": "status",
                        "severity": "warning",
                        "message": f"{env} status unreadable: {exc}",
                    }
                )
            signals += await self._probe(env, rel.get("url", ""))
        try:
            for e in await asyncio.to_thread(adapter.logs, since):
                if e.severity in ("error", "warning"):
                    signals.append(
                        {"source": e.source, "severity": e.severity, "message": e.message}
                    )
        except PlatformError as exc:
            signals.append(
                {"source": "logs", "severity": "warning", "message": f"logs unreadable: {exc}"}
            )
        signals += self.read_costs(adapter)
        data = self.load()
        data["last_upkeep"] = _iso()
        data["last_upkeep_reason"] = reason
        self.save(data)
        found = await self._file_signals(signals) if signals else []
        self.ctx.emit(
            "publish.upkeep", reason=reason, signals=len(signals), findings=len(found), agent=SENDER
        )
        return found

    async def _probe(self, env: str, url: str) -> list[dict[str, str]]:
        if not url or self.ctx.dry_run:
            return []
        import time

        import httpx

        start = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
                r = await client.get(url)
        except httpx.HTTPError as exc:
            return [
                {
                    "source": "uptime",
                    "severity": "error",
                    "message": f"{env} address did not answer: {type(exc).__name__}",
                }
            ]
        took = time.monotonic() - start
        if r.status_code >= 400:
            return [
                {
                    "source": "uptime",
                    "severity": "error",
                    "message": f"{env} address answers {r.status_code}",
                }
            ]
        if took > SLOW_S:
            return [
                {
                    "source": "uptime",
                    "severity": "warning",
                    "message": f"{env} address took {took:.1f}s to answer",
                }
            ]
        return []

    async def _file_signals(self, signals: list[dict[str, str]]) -> list[dict[str, Any]]:
        """Signals → findings (the Deployer groups them; code does when it cannot) → the
        register → the Product Owner's triage → backlog cards. Severe ones reach the founder."""
        from loompa.agents.deployer import DeployerAgent

        register = self.ctx.store.list_upkeep(self.ctx.slug, "open")
        findings: list[dict[str, str]] = []
        if not self.ctx.dry_run:
            try:
                findings = await DeployerAgent(self.ctx).triage_upkeep(signals, register)
            except Exception as exc:  # noqa: BLE001 - grouped in code below
                log.info("upkeep triage fell back to code: %s", exc)
        if not findings:
            findings = group_signals(signals)
        out = []
        new: list[tuple[dict[str, Any], dict[str, str]]] = []
        for f in findings:
            row, fresh = self.ctx.store.record_upkeep(
                self.ctx.slug,
                f["signature"],
                source=f.get("source", "upkeep"),
                title=f["title"],
                detail=f.get("detail", ""),
                severity=f["severity"],
            )
            out.append(row)
            if fresh or not row.get("story_id"):
                new.append((row, f))
        if new and self.active:
            from loompa.adoption import learn

            name = self.cfg.platform  # what the next factory on this platform should know (19.5)
            learn(
                name,
                "incidentes",
                "\n".join(f"- {f['title']}" for _, f in new),
                factory=self.ctx.slug,
            )
        if new:
            await self._to_backlog(new)
            known = {r["signature"]: r for r in self.ctx.store.list_upkeep(self.ctx.slug)}
            out = [known.get(r["signature"], r) for r in out]
        for _row, f in new:
            if f["severity"] == "high":
                self.ctx.inbox(
                    FounderMessage(
                        factory=self.ctx.slug,
                        kind=MessageKind.INFO,
                        sender=SENDER,
                        title="Problema no produto publicado",
                        context=f"{f['title']}\n\n{f.get('detail', '')}".strip(),
                        impact=(
                            "A correção entrou no backlog com prioridade alta e entra no próximo "
                            "sprint, ou neste, se você puxar na reunião."
                        ),
                        allow_free_text=False,
                    )
                )
        return out

    async def _to_backlog(self, new: list[tuple[dict[str, Any], dict[str, str]]]) -> None:
        from loompa.agents.product_owner import ProductOwnerAgent
        from loompa.backlog import TRIAGE_KEY, Triage
        from loompa.engine.state import StoryState

        po = ProductOwnerAgent(self.ctx)
        holder = StoryState(story_id="UPKEEP", title="Manutenção periódica do produto publicado")
        keyed = {f"F{i}": (row, f) for i, (row, f) in enumerate(new, 1)}
        verdicts = (
            {}
            if self.ctx.dry_run
            else await po.triage_findings(
                holder,
                [
                    {
                        "key": k,
                        "label": "Manutenção",
                        "title": f["title"],
                        "detail": f"{f.get('detail', '')} {f.get('proposal', '')}".strip(),
                    }
                    for k, (_, f) in keyed.items()
                ],
            )
        )
        for k, (row, f) in keyed.items():
            v = verdicts.get(k) or Triage(reviewed=bool(verdicts))
            if v.process_only:
                continue
            if v.duplicate_of:
                story_id = v.duplicate_of
            else:
                story_id = po.add_item(
                    v.title or f["title"],
                    (v.description or f"{f.get('detail', '')}\n\n{f.get('proposal', '')}").strip()
                    + "\n\nVisto na manutenção periódica do produto publicado."
                    + (f"\n\nSinal técnico:\n{f['evidence']}" if f.get("evidence") else ""),
                    epic=UPKEEP_EPIC,
                    priority={"high": 150, "medium": 300}.get(f["severity"], 500),
                    origin="upkeep",
                    kind=v.kind or "bugfix",
                    extra={TRIAGE_KEY: v.record(original=f["title"], rewritten=bool(v.title))},
                    after=v.after,
                    judged=v.reviewed,
                ).story_id
            self.ctx.store.update_upkeep(self.ctx.slug, row["signature"], story_id=story_id)

    # --------------------------------------------------------- 18.8 the bill
    def read_costs(self, adapter: Platform | None = None) -> list[dict[str, str]]:
        """The hosting bill of this month, kept for Finance; a projection over the budget is a
        note to the founder (once a month) and a signal."""
        adapter = adapter or self.adapter()
        now = _now()
        start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        try:
            costs = adapter.costs(start, now)
            budget = adapter.budget()
        except PlatformError as exc:
            return [
                {"source": "billing", "severity": "warning", "message": f"bill unreadable: {exc}"}
            ]
        days = calendar.monthrange(now.year, now.month)[1]
        elapsed = max((now - start).total_seconds() / 86400, 1.0)
        projected = round(costs.usd / elapsed * days, 2) if costs.known else None
        data = self.load()
        data["costs"] = {
            "known": costs.known,
            "usd": costs.usd,
            "projected": projected,
            "budget": self.cfg.budget_usd_month,
            "reason": costs.reason,
            "lines": costs.lines,
            "month": now.strftime("%Y-%m"),
            "at": _iso(),
            "provider_alert": budget.has_alert if budget.known else None,
        }
        if hasattr(self.ctx, "store"):
            self.ctx.store.sync_hosting_usage(
                self.ctx.slug,
                now.strftime("%Y-%m"),
                self.cfg.platform,
                costs.usd if costs.known else 0.0,
                costs.known,
            )
        over = bool(
            projected is not None
            and self.cfg.budget_usd_month
            and projected > self.cfg.budget_usd_month
        )
        if over and data.get("cost_note_month") != now.strftime("%Y-%m"):
            data["cost_note_month"] = now.strftime("%Y-%m")
            self.ctx.inbox(
                FounderMessage(
                    factory=self.ctx.slug,
                    kind=MessageKind.FINANCE,
                    sender="Finance Loompa",
                    title="A conta do servidor vai passar do orçamento",
                    context=(
                        f"Este mês a hospedagem já custou US$ {costs.usd:.2f}; nesse ritmo fecha "
                        f"o mês em cerca de US$ {projected:.2f}, acima dos US$ "
                        f"{self.cfg.budget_usd_month:.2f} do orçamento."
                    ),
                    impact=(
                        "O que costuma resolver: um plano diferente no provedor, guardar em cache "
                        "o que se repete, mudar a região, ou rever uma tarefa cara que roda "
                        "sozinha. A fábrica abriu um card para investigar."
                    ),
                    allow_free_text=False,
                )
            )
        self.save(data)
        if over:
            return [
                {
                    "source": "billing",
                    "severity": "warning",
                    "message": f"hosting bill projected at US$ {projected:.2f} for the month, "
                    f"budget US$ {self.cfg.budget_usd_month:.2f}",
                }
            ]
        return []

    def hosting(self) -> dict[str, Any]:
        """For Finance: the last reading of the hosting bill (empty when not published)."""
        if not self.active:
            return {}
        return dict(self.load().get("costs") or {}, platform=self.cfg.platform)

    def _recipes_view(self, data: dict[str, Any]) -> list[dict[str, Any]]:
        return _recipes_view_impl(self, data)

    def _adoptions(self) -> list[dict[str, Any]]:
        from loompa.adoption import Adopter

        return Adopter(self.ctx).all()

    # ------------------------------------------------------------- panel
    def overview(self) -> dict[str, Any]:
        data = self.load()
        out: dict[str, Any] = {
            "platform": self.cfg.platform,
            "label": CATALOGUE[self.cfg.platform].label if self.active else "",
            "choices": {k: {"label": v.label, "about": STRENGTHS[k]} for k, v in CATALOGUE.items()},
            "story_id": data.get("story_id", ""),
            "steps": [],
            "releases": data["releases"][-20:],
            "staging": self.current("staging"),
            "production": self.current("production"),
            "staging_due": bool(data.get("staging_due")),
            "last_upkeep": data.get("last_upkeep", ""),
            "register": self.ctx.store.list_upkeep(self.ctx.slug)[:30],
            "costs": data.get("costs") or {},
            "budget_usd_month": self.cfg.budget_usd_month,
            "learned": self.learned,
            "recipes": self._recipes_view(data),
            "adoptions": [
                {
                    k: a.get(k)
                    for k in (
                        "id",
                        "technology",
                        "area",
                        "status",
                        "viability_story",
                        "chain",
                        "adr",
                    )
                }
                for a in self._adoptions()
            ],
        }
        if self.active:
            for r in self.requirements():
                st = data["steps"].get(r.key, {})
                out["steps"].append(
                    {
                        "key": r.key,
                        "owner": r.owner,
                        "title": r.title,
                        "ok": bool(st.get("ok")) if r.owner == "founder" else None,
                        "missing": st.get("missing", ""),
                    }
                )
        return out


def _recipes_view_impl(pub: Publisher, data: dict[str, Any]) -> list[dict[str, Any]]:
    from loompa.platforms.recipe import RecipeError, load_recipe, recipes_in

    out = []
    for name in recipes_in(pub.ctx.root):
        state = (data.get("recipes") or {}).get(name) or {}
        try:
            recipe = load_recipe(pub.ctx.root, name)
            valid, label, current = True, recipe.label, state.get("hash") == recipe.digest
        except RecipeError:
            valid, label, current = False, name, False
        out.append(
            {
                "name": name,
                "label": label,
                "valid": valid,
                "approved": bool(state) and current,
                "proven": bool(state.get("proven")) and current,
                "in_use": pub.cfg.platform == name,
            }
        )
    return out


def signature_of(source: str, message: str) -> str:
    """A stable name for a signal: digits, ids and quotes out, so tomorrow's same error is the
    same problem."""
    text = re.sub(r"[0-9a-f]{8,}|\d+", "#", message.lower())
    text = re.sub(r"[\"'`].*?[\"'`]", "_", text)
    digest = hashlib.sha1(text.encode()).hexdigest()[:10]
    return f"{source}:{digest}"


_SOURCE_TITLE = {
    "deploy": "A publicação falhou ou não passou na conferência",
    "uptime": "O endereço do produto não respondeu bem",
    "status": "O provedor diz que uma versão não está no ar",
    "functions": "Erros nas funções do servidor",
    "worker": "Erros no servidor",
    "billing": "A conta do servidor está acima do orçamento",
    "logs": "Não foi possível ler os registros do servidor",
}


def group_signals(signals: list[dict[str, str]]) -> list[dict[str, str]]:
    """The code's own grouping, when no model is available: one finding per source and message
    shape, an error at least medium."""
    groups: dict[str, dict[str, str]] = {}
    for s in signals:
        sig = signature_of(s["source"], s["message"])
        sev = "medium" if s["severity"] == "error" else "low"
        if s["source"] in ("deploy", "uptime") and s["severity"] == "error":
            sev = "high"
        g = groups.setdefault(
            sig,
            {
                "signature": sig,
                "source": s["source"],
                "title": _SOURCE_TITLE.get(s["source"], "Sinal do produto publicado"),
                "detail": "",
                "severity": sev,
                "proposal": "Investigar a causa e corrigir.",
            },
        )
        g["detail"] = "O sinal se repetiu." if g["detail"] else "Visto na conferência periódica."
        g["evidence"] = (g.get("evidence", "") + "\n" + s["message"][:300]).strip()[:1200]
    return list(groups.values())
