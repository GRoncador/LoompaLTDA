"""The opening's operational side and the "ready for the first sprint" checklist (plan 27.2,
steps 2 and 5; 27.3.10: B10, A3, A4).

The opening brainstorm settles the product (vision, v1, what it does today). What it never
touched is operational: how the factory talks to GitHub, what to do with a deploy that already
runs, which environment the checks use, who can read the repository. Each is a fixed question in
the inbox (no model), asked once when it applies; the answers go to the config. The checklist
says what is settled, and the first Sprint Meeting opens only with the required items done.
"""

from __future__ import annotations

import json
from typing import Any

from loompa.comms import FounderAnswer, FounderMessage, MessageKind, Option

REF_GIT = "opening:git"
REF_DEPLOY = "opening:deploy"
REF_BUDGET = "opening:budget"
BUDGET_CHOICES = {"w2": 2.0, "w5": 5.0, "w10": 10.0, "w20": 20.0}  # US$ a week
GIT_CHOICES = ("local", "pull_request", "push")
DEPLOY_CHOICES = ("keep", "factory")
ADAPTERS = ("firebase", "cloudflare")  # deploy targets the factory has its own adapter for


def _audit(ctx: Any) -> dict[str, Any]:
    try:
        return json.loads(ctx.factory.paths.audit_json.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def ask_all(ctx: Any) -> list[str]:
    """Every operational question that applies and was not asked yet. The ones asked."""
    from loompa import product_env, visibility

    asked = []
    if visibility.ask(ctx):
        asked.append("visibility")
    if ask_git(ctx):
        asked.append("git")
    if ask_deploy(ctx):
        asked.append("deploy")
    if product_env.ask(ctx, ctx.root):
        asked.append("checks")
    if ask_budget(ctx):
        asked.append("budget")
    return asked


def _others_weekly(ctx: Any) -> float:
    """What the hub's other factories may spend a week, together (plan 27.3.12, A5)."""
    from pathlib import Path

    from loompa.config import ConfigStore
    from loompa.config.store import load_config

    total = 0.0
    try:
        registry = ConfigStore().load()
    except Exception:  # noqa: BLE001 - the question goes without the sum
        return 0.0
    for ref in registry.factories:
        if ref.slug == ctx.slug or not (Path(ref.path) / ".loompa" / "config.yaml").is_file():
            continue
        try:
            b = load_config(Path(ref.path)).budget
        except Exception:  # noqa: BLE001
            continue
        total += b.cap_usd if b.period == "weekly" else b.cap_usd / 4.33
    return total


def ask_budget(ctx: Any) -> bool:
    """How much this factory may spend a week, asked once (plan 27.3.12, A5): each factory was
    born with US$ 5 a week and US$ 1 a story without anyone choosing it."""
    if ctx.store.get(REF_BUDGET):
        return False
    b = ctx.config.budget
    now = b.cap_usd if b.period == "weekly" else b.cap_usd / 4.33
    others = _others_weekly(ctx)
    lines = [f"• Hoje esta fábrica pode gastar até US$ {now:.2f} por semana com modelos de IA."]
    if others:
        lines.append(
            f"• As suas outras fábricas somam até US$ {others:.2f} por semana; com esta, "
            f"US$ {others + now:.2f}."
        )
    lines.append("• Ao chegar no teto, a fábrica para e pergunta antes de gastar mais.")
    current = min(BUDGET_CHOICES, key=lambda k: abs(BUDGET_CHOICES[k] - now))
    options = [
        Option(key=k, label=f"US$ {v:.0f} por semana", recommended=k == current)
        for k, v in BUDGET_CHOICES.items()
    ]
    ctx.inbox(
        FounderMessage(
            factory=ctx.slug,
            kind=MessageKind.DECISION,
            sender="Master Loompa",
            title="Quanto esta fábrica pode gastar por semana?",
            context="\n".join(lines),
            options=options,
            allow_free_text=True,  # another value, in dollars
            technical_ref=REF_BUDGET,
        )
    )
    ctx.store.set(REF_BUDGET, "asked")
    return True


def _dollars(text: str) -> float | None:
    import re

    m = re.search(r"\d+(?:[.,]\d+)?", text or "")
    if not m:
        return None
    value = float(m.group(0).replace(",", "."))
    return value if 0 < value <= 1000 else None


def ask_git(ctx: Any) -> bool:
    from loompa.visibility import has_origin

    if ctx.store.get(REF_GIT) or not has_origin(ctx.root):
        return False
    ctx.inbox(
        FounderMessage(
            factory=ctx.slug,
            kind=MessageKind.DECISION,
            sender="Deployer Loompa",
            title="O que a fábrica faz com o GitHub?",
            context=(
                "• O produto tem uma cópia no GitHub.\n"
                "• Antes de cada história, a fábrica confere se lá há mudanças que esta máquina "
                "não tem, e avisa.\n"
                "• Falta decidir se as entregas aprovadas vão para lá."
            ),
            options=[
                Option(
                    key="local",
                    label="Só nesta máquina",
                    description="Você envia ao GitHub quando quiser.",
                    recommended=True,
                ),
                Option(
                    key="pull_request",
                    label="Um pedido de revisão por entrega",
                    description="Cada entrega vira um pedido no GitHub, para revisar lá.",
                ),
                Option(
                    key="push",
                    label="Enviar cada entrega aprovada",
                    description="Pode disparar a publicação automática, se o GitHub tiver uma.",
                ),
            ],
            allow_free_text=False,
            technical_ref=REF_GIT,
        )
    )
    ctx.store.set(REF_GIT, "asked")
    return True


def ask_deploy(ctx: Any) -> bool:
    workflows = _audit(ctx).get("deploy_workflows") or []
    if ctx.store.get(REF_DEPLOY) or not workflows:
        return False
    targets = sorted({str(w.get("target") or "") for w in workflows} - {""})
    on_push = any(w.get("on_push") for w in workflows)
    where = ", ".join(targets) or "um serviço de hospedagem"
    lines = [f"• O GitHub já publica o produto no {where} sozinho."]
    if on_push:
        lines.append("• Ele publica a cada envio para a versão principal.")
    lines.append("• A fábrica não publica nada enquanto você não decidir.")
    ctx.inbox(
        FounderMessage(
            factory=ctx.slug,
            kind=MessageKind.DECISION,
            sender="Deployer Loompa",
            title="Quem publica o produto?",
            context="\n".join(lines),
            options=[
                Option(
                    key="keep",
                    label="O GitHub, como hoje",
                    description="A fábrica entrega aqui; publicar continua com o GitHub.",
                    recommended=True,
                ),
                Option(
                    key="factory",
                    label="A fábrica passa a publicar",
                    description=(
                        "Com versão de teste e aceite antes de ir ao ar. Desligue a publicação "
                        "automática do GitHub para não haver dois caminhos."
                    ),
                ),
            ],
            allow_free_text=False,
            technical_ref=REF_DEPLOY,
        )
    )
    ctx.store.set(REF_DEPLOY, "asked")
    return True


def on_answer(ctx: Any, msg: FounderMessage, answer: FounderAnswer) -> bool:
    ref, key = msg.technical_ref or "", answer.option_key
    if ref == REF_GIT and key in GIT_CHOICES:
        ctx.config.git.remote = key
        ctx.factory.save()
        ctx.store.set(REF_GIT, "answered")
        ctx.emit("opening.git", remote=key)
        return True
    if ref == REF_BUDGET:
        value = BUDGET_CHOICES.get(key or "") or _dollars(answer.text or "")
        if value is None:
            return False
        b = ctx.config.budget
        b.period, b.cap_usd = "weekly", value
        ctx.factory.save()
        ctx.store.set(REF_BUDGET, "answered")
        ctx.emit("opening.budget", cap_usd=value)
        return True
    if ref == REF_DEPLOY and key in DEPLOY_CHOICES:
        if key == "factory":
            targets = {
                str(w.get("target") or "").lower()
                for w in _audit(ctx).get("deploy_workflows") or []
            }
            known = [t for t in targets if t in ADAPTERS]
            ctx.config.publish.platform = known[0] if len(known) == 1 else "undecided"
        ctx.factory.save()
        ctx.store.set(REF_DEPLOY, "answered")
        ctx.emit("opening.deploy", choice=key)
        return True
    return False


# ------------------------------------------------------------------ the checklist
def readiness(ctx: Any) -> list[dict[str, Any]]:
    """What the opening settled, in the founder's words: each item `key`, `label`, `ok` and
    `required` (the first Sprint Meeting waits for the required ones)."""
    from loompa import baseline, visibility
    from loompa.kickoff import DONE_KEY, needs_kickoff
    from loompa.product_env import product_env
    from loompa.run_contract import CONTRACT

    items: list[dict[str, Any]] = []

    def add(key: str, label: str, ok: bool, required: bool) -> None:
        items.append({"key": key, "label": label, "ok": bool(ok), "required": required})

    add(
        "kickoff",
        "Conversa de abertura aprovada",
        not needs_kickoff(ctx) or bool(ctx.store.get(DONE_KEY)),
        True,
    )
    if ctx.config.factory.mode == "brownfield":
        add("baseline", "Base do produto conferida", bool(baseline.last(ctx)), False)
    # a question is required once it was asked: a factory made before these questions existed
    # is never held by one nobody put to its founder
    if ctx.store.get(REF_GIT):
        add("git", "Decidido o que vai ao GitHub", ctx.store.get(REF_GIT) == "answered", True)
    if ctx.store.get(visibility.REF) or ctx.config.git.visibility != "unknown":
        add(
            "visibility",
            "Decidido quem pode ver o repositório",
            ctx.config.git.visibility != "unknown",
            True,
        )
    if ctx.store.get(REF_DEPLOY):
        add("deploy", "Decidido quem publica", ctx.store.get(REF_DEPLOY) == "answered", True)
    if ctx.store.get(REF_BUDGET):
        add("budget", "Decidido o teto de gasto", ctx.store.get(REF_BUDGET) == "answered", True)
    env = product_env(ctx.root)
    if env.names and (ctx.config.checks.asked or ctx.config.checks.target != "undecided"):
        add(
            "checks",
            "Decidido o ambiente das checagens",
            ctx.config.checks.target != "undecided",
            True,
        )
        if ctx.config.checks.target in ("test", "production"):
            add("keys", "Chaves do produto guardadas", not env.missing and not env.held, False)
    add(
        "run",
        "A fábrica sabe abrir o produto",
        (ctx.root / CONTRACT).is_file(),
        False,  # the first card of the opening writes it
    )
    return items


def pending_required(ctx: Any) -> list[str]:
    return [i["label"] for i in readiness(ctx) if i["required"] and not i["ok"]]
