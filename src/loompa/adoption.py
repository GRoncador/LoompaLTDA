"""Adopting a technology the factory does not know (plan Phase 19, ADR-0046).

The founder names it in a conversation (`adopt` op) and the factory turns it into an epic:

1. **viability** (19.2): a research story through the Product Owner, with what earlier factories
   learned about the same technology (the hub's knowledge base, 19.5);
2. **decision** (19.3): once the study is delivered, the founder answers *seguir com X?*; the
   answer becomes a product ADR, a line in the constitution's "Decisões de tecnologia" and an entry
   in the knowledge base, and on *yes* the Product Owner files the chain: adaptation and migration
   plan → installation → data migration (when there is data) → operation recipe (hosting);
3. the roles follow the decision because it lives where they already read: the constitution and
   the ADR precedents. For hosting, the recipe's approval (`publishing`) makes it the platform.

State: the `adoptions` kv entry, one record per technology and factory.
"""

from __future__ import annotations

import json
import re
import unicodedata
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from loompa import cuts
from loompa.comms import FounderAnswer, FounderMessage, MessageKind, Option
from loompa.config.secrets import hub_home

if TYPE_CHECKING:
    from loompa.engine.context import EngineContext

KV = "adoptions"
REF_DECIDE = "adopt:decide:"  # + adoption id
SENDER = "Architect Loompa"
AREAS = {
    "hosting": "hospedagem",
    "database": "banco de dados",
    "auth": "login e contas",
    "payments": "pagamentos",
    "email": "envio de e-mails",
    "storage": "armazenamento de arquivos",
    "framework": "framework",
    "language": "linguagem",
    "other": "outra área",
}
DATA_AREAS = ("database", "auth", "storage", "payments")  # adopting one may move data
TECH_SECTION = "## Decisões de tecnologia"


def slugify(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "tecnologia"


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


# ------------------------------------------------------------------ knowledge base (19.5)
def knowledge_path(technology: str) -> Path:
    return hub_home() / "knowledge" / "tech" / f"{slugify(technology)}.md"


def knowledge(technology: str) -> str:
    path = knowledge_path(technology)
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def learn(technology: str, heading: str, text: str, *, factory: str = "") -> Path:
    """Append what one factory learned about a technology, for every factory of this founder."""
    path = knowledge_path(technology)
    path.parent.mkdir(parents=True, exist_ok=True)
    head = "" if path.is_file() else f"# {technology}\n\nO que as fábricas aprenderam.\n"
    stamp = datetime.now(UTC).date().isoformat()
    where = f" · {factory}" if factory else ""
    with path.open("a", encoding="utf-8") as fh:
        fh.write(f"{head}\n## {stamp}{where} · {heading}\n\n{text.strip()}\n")
    return path


class Adopter:
    def __init__(self, ctx: EngineContext):
        self.ctx = ctx

    # ---------------------------------------------------------------- state
    def all(self) -> list[dict[str, Any]]:
        raw = self.ctx.store.get(KV)
        try:
            return list(json.loads(raw)) if raw else []
        except ValueError:
            return []

    def _save(self, items: list[dict[str, Any]]) -> None:
        self.ctx.store.set(KV, json.dumps(items, ensure_ascii=False))

    def get(self, adoption_id: str) -> dict[str, Any] | None:
        return next((a for a in self.all() if a["id"] == adoption_id), None)

    def _put(self, item: dict[str, Any]) -> None:
        items = [a for a in self.all() if a["id"] != item["id"]] + [item]
        self._save(sorted(items, key=lambda a: a["id"]))

    def open_for(self, technology: str) -> dict[str, Any] | None:
        slug = slugify(technology)
        return next(
            (
                a
                for a in self.all()
                if a["slug"] == slug and a["status"] in ("studying", "deciding")
            ),
            None,
        )

    def decided(self, area: str | None = None) -> list[dict[str, Any]]:
        return [
            a
            for a in self.all()
            if a["status"] == "adopting" and (area is None or a["area"] == area)
        ]

    # ---------------------------------------------------------- 19.1, 19.2
    async def start(
        self, technology: str, *, area: str = "other", why: str = "", where: str = ""
    ) -> dict[str, Any]:
        """Open the epic and file the viability study. A second request for a technology already
        being studied returns the open one."""
        from loompa.agents.product_owner import ProductOwnerAgent
        from loompa.lifecycle import Lifecycle

        technology = technology.strip()[:60]
        if not technology:
            raise ValueError("diga qual tecnologia")
        area = area if area in AREAS else "other"
        if (same := self.open_for(technology)) is not None:
            return same
        n = len(self.all()) + 1
        epic_name = f"Adotar {technology}"
        life = Lifecycle(self.ctx)
        epic = life.epic_by_name(epic_name)
        epic_id = (
            epic["id"]
            if epic
            else life.create_epic(
                epic_name,
                goal=f"Decidir e, se for o caso, passar a usar {technology} para {AREAS[area]}.",
                why=why or "pedido do fundador",
                status="running",  # the founder asked for it now: it does not queue (ADR-0067)
            )
        )
        known = knowledge(technology)
        description = (
            f"Avaliar se vale usar {technology} para {AREAS[area]} neste produto"
            + (f", porque: {why}" if why else "")
            + ".\n\nResponder, com fontes:\n"
            "• quanto custa no uso esperado do produto e se cabe no orçamento;\n"
            "• limites e termos de uso que importam (por exemplo, plano gratuito que proíbe uso "
            "comercial, cotas, regiões);\n"
            "• o quanto prende o produto ao fornecedor e como sair depois;\n"
            "• se combina com a stack e as decisões já registradas na constituição, e o que teria "
            "de mudar no código;\n"
            "• o que só o fundador pode fazer (conta, cartão, chave, termos);\n"
            + (
                "• se o fornecedor tem programa de linha de comando ou API para publicar uma versão "
                "de teste, pôr no ar a mesma versão, voltar à anterior, ler o estado, os registros "
                "de erro e os custos;\n"
                if area == "hosting"
                else ""
            )
            + "• alternativas próximas e quando seriam melhores.\n\n"
            "Termina com uma recomendação clara: seguir ou não, e por quê."
            + (
                f"\n\nO que outras fábricas já aprenderam sobre {technology}:\n{cuts.cut(known, 2500, tail=True)}"
                if known
                else ""
            )
        )
        po = ProductOwnerAgent(self.ctx)
        added = po.add_item(
            f"Viabilidade: {technology} para {AREAS[area]}",
            description,
            epic=epic_name,
            priority=200,
            origin="founder",
            kind="research",
        )
        life.link(added.story_id, epic_name)
        item = {
            "id": f"A-{n:03d}",
            "technology": technology,
            "slug": slugify(technology),
            "area": area,
            "why": why,
            "where": where,
            "status": "studying",
            "epic_id": epic_id,
            "viability_story": added.story_id,
            "chain": [],
            "created_at": _now(),
        }
        self._put(item)
        self.ctx.emit(
            "adoption.started",
            adoption=item["id"],
            technology=technology,
            area=area,
            story_id=added.story_id,
        )
        return item

    # ------------------------------------------------------------- 19.3
    def tick(self) -> list[str]:
        """Studies delivered since the last look become the founder's decision card."""
        asked = []
        for item in self.all():
            if item["status"] != "studying":
                continue
            row = self.ctx.store.get_story(item["viability_story"]) or {}
            stage = str(row.get("stage") or "")
            if stage == "CANCELLED":
                item["status"] = "dropped"
                self._put(item)
                continue
            if stage != "DONE":
                continue
            research = ((row.get("state") or {}).get("extra") or {}).get("research") or {}
            msg = self._ask(item, research)
            item["status"] = "deciding"
            item["message_id"] = msg.id
            item["study"] = {
                "summary": cuts.cut(str(research.get("summary") or ""), 1500),
                "recommendation": cuts.cut(str(research.get("recommendation") or ""), 800),
                "sources": [str(s) for s in (research.get("sources") or [])][:12],
            }
            self._put(item)
            learn(
                item["technology"],
                f"viabilidade para {AREAS[item['area']]}",
                f"{item['study']['summary']}\n\nRecomendação: {item['study']['recommendation']}"
                + (
                    "\n\nFontes:\n" + "\n".join(f"- {s}" for s in item["study"]["sources"])
                    if item["study"]["sources"]
                    else ""
                ),
                factory=self.ctx.slug,
            )
            asked.append(item["id"])
        return asked

    def _ask(self, item: dict[str, Any], research: dict[str, Any]) -> FounderMessage:
        rec = str(research.get("recommendation") or "").strip()
        return self.ctx.inbox(
            FounderMessage(
                factory=self.ctx.slug,
                kind=MessageKind.DECISION,
                sender=SENDER,
                title=f"Seguir com {item['technology']}?"[:60],
                context=(
                    f"O estudo sobre usar {item['technology']} para {AREAS[item['area']]} está "
                    f"pronto (história {item['viability_story']})."
                    + (f"\n\nRecomendação do estudo: {rec}" if rec else "")
                ),
                impact=(
                    "Seguindo, a decisão fica registrada e a fábrica planeja a adaptação, instala "
                    "e migra o que for preciso, em histórias que você vê no backlog. Não seguindo, "
                    "a decisão também fica registrada e nada muda no produto."
                ),
                options=[
                    Option(key="go", label=f"Seguir com {item['technology']}", recommended=True),
                    Option(key="no", label="Não seguir"),
                ],
                allow_free_text=True,
                technical_ref=REF_DECIDE + item["id"],
            )
        )

    def on_answer(self, msg: FounderMessage, answer: FounderAnswer) -> Any:
        ref = msg.technical_ref or ""
        if not ref.startswith(REF_DECIDE) or answer.option_key not in ("go", "no"):
            return None
        return self.decide(
            ref.removeprefix(REF_DECIDE), answer.option_key == "go", note=answer.text or ""
        )

    async def decide(self, adoption_id: str, go: bool, *, note: str = "") -> dict[str, Any]:
        from loompa.agents.architect import ArchitectAgent

        item = self.get(adoption_id)
        if item is None or item["status"] not in ("studying", "deciding"):
            raise ValueError("esta adoção não espera decisão")
        tech, area = item["technology"], AREAS[item["area"]]
        study = item.get("study") or {}
        verdict = "seguir" if go else "não seguir"
        body = (
            f"## Context\n\nThe founder asked to use {tech} for {item['area']}"
            + (f" ({item['why']})" if item["why"] else "")
            + f". Viability study: story {item['viability_story']}.\n\n"
            f"{study.get('summary', '')}\n\nRecommendation of the study: "
            f"{study.get('recommendation', '')}\n\n## Decision\n\nThe founder chose to "
            f"{'adopt' if go else 'not adopt'} {tech} for {item['area']}."
            + (f" Founder's note: {note}" if note else "")
            + "\n\n## Consequences\n\n"
            + (
                f"Every role follows it: new work uses {tech} for {item['area']}; the adoption "
                f"epic plans, installs and migrates. Changing it is a new adoption."
                if go
                else f"{tech} is not used for {item['area']}; a new request opens a new study."
            )
        )
        architect = ArchitectAgent(self.ctx)
        adr = architect.write_adr(
            f"{'Adopt' if go else 'Do not adopt'} {tech} for {item['area']}", body
        )
        record_tech_decision(
            self.ctx,
            f"{tech} para {area}: "
            + ("adotado" if go else "não adotado")
            + f" ({datetime.now(UTC).date().isoformat()}, {Path(adr).stem})"
            + (f". {note}" if note else ""),
        )
        learn(tech, f"decisão: {verdict}", f"Área: {area}. {note}".strip(), factory=self.ctx.slug)
        item["status"] = "adopting" if go else "rejected"
        item["decided_at"] = _now()
        item["adr"] = Path(adr).name
        if go:
            item["chain"] = self._file_chain(item)
        else:
            from loompa.lifecycle import Lifecycle

            try:
                Lifecycle(self.ctx).set_epic_status(item["epic_id"], "dropped")
            except ValueError:
                pass
        self._put(item)
        self.ctx.emit("adoption.decided", adoption=item["id"], technology=tech, go=go)
        return item

    def _file_chain(self, item: dict[str, Any]) -> list[str]:
        from loompa.agents.product_owner import ProductOwnerAgent
        from loompa.lifecycle import Lifecycle

        tech, area = item["technology"], item["area"]
        epic = f"Adotar {tech}"
        steps: list[tuple[str, str, str]] = [
            (
                f"Plano de adaptação para {tech}",
                "research",
                f"Com a decisão de usar {tech} para {AREAS[area]} registrada, montar o plano: o que "
                "muda no código e na configuração, em que ordem, o que migra e como voltar atrás se "
                f"algo der errado. Partir do estudo de viabilidade ({item['viability_story']}).",
            ),
            (
                f"Instalar e adaptar o produto para {tech}",
                "feature",
                f"Seguir o plano de adaptação para passar a usar {tech} para {AREAS[area]}, com "
                "testes que provem que o produto continua funcionando. Chaves e contas não entram "
                "no código: o que só o fundador pode fazer chega na Caixa de Entrada.",
            ),
        ]
        if area in DATA_AREAS:
            steps.append(
                (
                    f"Migrar os dados para {tech}",
                    "feature",
                    f"Levar os dados existentes para {tech} com um passo de conferência antes e "
                    "depois, e um caminho de volta. Cada passo que não puder ser desfeito pede o "
                    "aceite do fundador antes de rodar.",
                )
            )
        if area == "hosting":
            steps.append(
                (
                    f"Receita de operação de {tech}",
                    "feature",
                    f"Escrever a receita de operação de {tech} em .loompa/platforms/"
                    f"{item['slug']}.yaml, no formato de receita da fábrica: os programas que "
                    "roda, as variáveis que lê, os passos do fundador (conta, chave, cobrança, "
                    "alerta de orçamento) e os comandos de publicar a versão de teste, pôr no ar "
                    "a mesma versão, voltar à anterior e conferir o estado, cada um com a "
                    "expressão que acha o endereço na saída. O fundador aprova a receita e a "
                    "fábrica a ensaia na versão de teste antes de usar em produção.",
                )
            )
        po, life = ProductOwnerAgent(self.ctx), Lifecycle(self.ctx)
        ids: list[str] = []
        for title, kind, text in steps:
            added = po.add_item(title, text, epic=epic, priority=200, origin="founder", kind=kind)
            life.link(added.story_id, epic)
            if ids:
                po.set_dependencies(added.story_id, [ids[-1]])
            ids.append(added.story_id)
        return ids


def record_tech_decision(ctx: EngineContext, line: str) -> None:
    """One line under the constitution's "Decisões de tecnologia": every role reads it."""
    path = ctx.factory.paths.constitution
    text = path.read_text(encoding="utf-8") if path.is_file() else "# Constitution\n"
    entry = f"- {line}"
    if entry in text:
        return
    if TECH_SECTION in text:
        head, rest = text.split(TECH_SECTION, 1)
        nxt = re.search(r"^## ", rest, re.M)
        body, tail = (rest[: nxt.start()], rest[nxt.start() :]) if nxt else (rest, "")
        text = f"{head}{TECH_SECTION}{body.rstrip()}\n{entry}\n\n{tail}".rstrip() + "\n"
    else:
        text = (
            text.rstrip()
            + f"\n\n{TECH_SECTION}\n\nO que o fundador decidiu usar (ou não) e onde. Toda "
            "história segue estas decisões; mudar uma é uma nova adoção.\n\n" + entry + "\n"
        )
    path.write_text(text, encoding="utf-8")
    ctx.memory.index_file(path, kind="constitution", doc_id="constitution.md")
    ctx.emit("constitution.tech_decision", line=line[:200])
