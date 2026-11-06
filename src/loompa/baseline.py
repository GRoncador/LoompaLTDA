"""The product's base at the opening (plan 27.3.8, B7).

A repository that already exists is run once when its factory opens: install, tests and lint, as
the scanner suggested them. Before, a suite that needed an emulator or an `.env`, or was already
red, only showed in the first sprint, with the line's own card at the top. Now the founder sees
the result in the inbox and decides: keep the commands, give another one, or have a card to fix
the base. No card is filed without that answer (the founder's rule: no card he did not ask for).
"""

from __future__ import annotations

import json
import logging
import shlex
from datetime import UTC, datetime
from typing import Any

from loompa.comms import FounderAnswer, FounderMessage, MessageKind, Option
from loompa.engine.state import StoryState

log = logging.getLogger(__name__)

KEY = "opening:baseline"
REF = "baseline:opening"
TEST_TIMEOUT_S = 900
LINT_TIMEOUT_S = 300
TAIL = 1500


def last(ctx: Any) -> dict[str, Any]:
    try:
        data = json.loads(ctx.store.get(KEY) or "{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


async def run_baseline(ctx: Any, *, notify: bool = True) -> dict[str, Any]:
    """Install, tests and lint once in the main checkout; the result is kept and, with
    `notify`, told to the founder with options. Nothing in the repository is changed."""
    from loompa.aci.runner import run_command
    from loompa.onboarding.greenfield import test_command_for
    from loompa.run_contract import ensure_installed

    root = ctx.root
    q = ctx.config.quality
    result: dict[str, Any] = {"at": datetime.now(UTC).isoformat(timespec="seconds")}
    result["install"] = await ensure_installed(root)
    test = test_command_for(q.test_command or "", root)
    result["test"] = await _run(run_command, test, root, TEST_TIMEOUT_S) if test else None
    lint = q.lint_command or ""
    result["lint"] = await _run(run_command, lint, root, LINT_TIMEOUT_S) if lint else None
    ctx.store.set(KEY, json.dumps(result))
    ctx.emit(
        "opening.baseline",
        install_ok=not result["install"],
        test_ok=(result["test"] or {}).get("ok"),
        lint_ok=(result["lint"] or {}).get("ok"),
    )
    if notify:
        ctx.inbox(note(ctx, result))
    return result


async def _run(run_command: Any, command: str, root: Any, timeout: int) -> dict[str, Any]:
    res = await run_command(command, root, timeout=timeout, idle_timeout=300)
    tail = (res.stdout + "\n" + res.stderr).strip()[-TAIL:]
    return {"command": command, "ok": res.ok, "code": res.returncode, "tail": tail}


def green(result: dict[str, Any]) -> bool | None:
    """True all green, False something failed, None no tests to run."""
    test, lint = result.get("test"), result.get("lint")
    if result.get("install") or (test and not test["ok"]) or (lint and not lint["ok"]):
        return False
    return None if not test else True


def note(ctx: Any, result: dict[str, Any]) -> FounderMessage:
    test, lint = result.get("test"), result.get("lint")
    lines: list[str] = []
    if result.get("install"):
        lines.append("• A instalação das dependências falhou.")
    if test:
        lines.append("• Testes: " + ("passaram." if test["ok"] else "falharam."))
    else:
        lines.append("• A fábrica não achou testes que saiba rodar.")
    if lint:
        lines.append(
            "• Ferramenta de estilo: " + ("passou." if lint["ok"] else "apontou problemas.")
        )
    state = green(result)
    change = Option(
        key="change",
        label="Usar outro comando de testes",
        description="Escreva no campo de texto o comando que você usa para rodar os testes.",
    )
    if state is True:
        title = "A base do produto está verde"
        lines.append("• Nada foi mudado no produto: só rodei o que já existe.")
        options = [
            Option(key="confirm", label="Usar estes comandos", recommended=True),
            change,
        ]
        impact = "Com a base verde, cada entrega é conferida com os testes que o produto já tem."
    elif state is False:
        title = "A base do produto já está com falhas"
        lines.append("• As falhas são de antes da fábrica: nada foi mudado no produto.")
        options = [
            Option(
                key="fix",
                label="Criar um card para consertar a base",
                description="O card entra no backlog e vai para um sprint quando você quiser.",
                recommended=True,
            ),
            Option(key="keep", label="Seguir assim por enquanto"),
            change,
        ]
        impact = (
            "Enquanto a base estiver vermelha, cada entrega herda essas falhas e a fábrica não "
            "consegue separar o que ela quebrou do que já estava quebrado."
        )
    else:
        title = "O produto ainda não tem testes"
        lines.append("• Cada história vai trazer os testes do que muda.")
        options = [Option(key="keep", label="Seguir assim", recommended=True), change]
        impact = "O que já existe fica sem verificação automática até uma história pedir."
    return FounderMessage(
        factory=ctx.slug,
        kind=MessageKind.DECISION,
        sender="Inspector Loompa",
        title=title,
        context="\n".join(lines),
        impact=impact,
        options=options,
        allow_free_text=True,
        technical_ref=REF,
    )


def on_answer(ctx: Any, msg: FounderMessage, answer: FounderAnswer) -> Any:
    """The founder's answer to the base note. A card only on "fix" (returned as work to run
    beside the reply); "change" sets the test command he wrote."""
    if (msg.technical_ref or "") != REF:
        return None
    key = answer.option_key
    if key == "change":
        command = (answer.text or "").strip()
        try:
            ok = bool(command) and bool(shlex.split(command))
        except ValueError:
            ok = False
        if ok:
            ctx.config.quality.test_command = command
            ctx.factory.save()
            ctx.emit("opening.baseline_command", changed=True)
        return None
    if key == "confirm":
        ctx.emit("opening.baseline_command", changed=False)
        return None
    if key == "fix":
        return file_fix_card(ctx)
    return None


async def file_fix_card(ctx: Any) -> str | None:
    """ "Consertar a base", through the Product Owner's triage like any direct entry (ADR-0017)."""
    from loompa.agents.product_owner import ProductOwnerAgent
    from loompa.backlog import TRIAGE_KEY, Triage

    result = last(ctx)
    failing = [
        f"{name}: `{r['command']}` (exit {r['code']})\n{r['tail']}"
        for name in ("test", "lint")
        if (r := result.get(name)) and not r["ok"]
    ]
    if result.get("install"):
        failing.insert(0, f"install: {result['install']}")
    title = "Consertar a base de testes do produto"
    detail = (
        "Na abertura da fábrica a base já falhava, antes de qualquer mudança: deixar install, "
        "testes e lint passando sem mudar o comportamento do produto."
    )
    po = ProductOwnerAgent(ctx)
    holder = StoryState(story_id="BASELINE", title="Base na abertura")
    try:
        verdicts = (
            {}
            if ctx.dry_run
            else await po.triage_findings(
                holder, [{"key": "F1", "label": "Base", "title": title, "detail": detail}]
            )
        )
        v = verdicts.get("F1") or Triage(reviewed=bool(verdicts))
        if v.process_only:
            return None
        story_id = (
            v.duplicate_of
            or po.add_item(
                v.title or title,
                (v.description or detail)
                + "\n\nPedido pelo fundador depois de ver a base na abertura."
                + ("\n\nSinal técnico:\n" + "\n\n".join(failing) if failing else ""),
                priority=1,
                origin="opening",
                kind=v.kind or "bugfix",
                extra={TRIAGE_KEY: v.record(original=title, rewritten=bool(v.title))},
                after=v.after,
                judged=v.reviewed,
            ).story_id
        )
    except Exception:  # noqa: BLE001 - the founder has the note; the log has the rest
        log.exception("could not file the baseline card")
        return None
    ctx.emit("opening.baseline_card", story_id=story_id)
    return story_id
