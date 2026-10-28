"""The Sprint Meeting's opening and the Product Owner's readiness signals, counted in code
(ADR-0062). No model is called: every fact here is already in the store.

* `product_status` is the Product Manager's opening: the product's phase (a commercial product
  only), its epics, the challenges and the numbers. The Product Owner's sprint summary follows it
  (`agents.master.facts_text`), so the founder reads where the product stands before where the
  work stands.
* `readiness_signals` is what the Product Owner's sprint proposal knows about each waiting card
  without reading the code: its dependencies, earlier attempts, files it names that no longer
  exist and the factory's findings about it. Reading the code is the plan's job, with the spec in
  hand (ADR-0062 §4), so the meeting only weighs what was measured already.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

from loompa.backlog import RESTART_OF_KEY
from loompa.comms.executive import clip
from loompa.engine.state import Stage
from loompa.lifecycle import EPIC_LANE

if TYPE_CHECKING:
    from loompa.engine.context import EngineContext

PM_NAME = "Product Manager Loompa"


def _n(count: int, one: str, many: str) -> str:
    return f"{count} {one if count == 1 else many}"


def _day(iso: str | None) -> str:
    return f"{iso[8:10]}/{iso[5:7]}" if iso and len(iso) >= 10 else ""


def _usd(v: float) -> str:
    return f"US$ {v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _hours(seconds: float) -> str:
    h = seconds / 3600
    return f"{h:.1f} h".replace(".", ",") if h < 10 else f"{round(h)} h"


# ------------------------------------------------------------------ the PM's opening


def product_status(ctx: EngineContext) -> str:
    """The Product Manager's opening of a Sprint Meeting, in plain pt-BR, one block per subject:
    phase (commercial product), epics, challenges, numbers."""
    from loompa.factory_kind import profile
    from loompa.lifecycle import Lifecycle

    lc = Lifecycle(ctx)
    cur = lc.current()
    rows = ctx.store.list_stories(ctx.slug)
    blocks = ["Status do produto"]
    commercial = profile(ctx.config).kind == "commercial"
    # a personal product has no phases (ADR-0069): the epics stand alone
    if cur is not None:
        blocks.append(_phase_block(lc, cur))
    blocks.append(_epics_block(lc, cur, rows))
    blocks.append(_challenges_block(ctx, cur if commercial else None, rows))
    blocks.append(_numbers_block(ctx, rows))
    return "\n\n".join(b for b in blocks if b)


def _phase_block(lc: Any, cur: dict[str, Any]) -> str:
    since = _day(cur.get("started_at"))
    lines = [f"Fase: {cur['name']}" + (f" (desde {since})" if since else "")]
    lines.append(f"• Objetivo: {clip(cur.get('goal') or '', 200) or 'ainda não escrito'}")
    lines.append(
        f"• Critério de saída: {clip(cur.get('exit_criterion') or '', 200) or 'ainda não definido'}"
    )
    if cur.get("measure"):
        lines.append(f"• Como medir: {clip(cur['measure'], 200)}")
    if metric := lc.metric_line(cur):
        lines.append(f"• Métrica de saída: {clip(metric, 200)}")
    if cur.get("deadline"):
        lines.append(f"• Prazo: {_day(cur['deadline'])}")
    if float(cur.get("budget_usd") or 0):
        lines.append(
            f"• Orçamento: {_usd(lc.phase_spent())} de {_usd(float(cur['budget_usd']))} gastos; "
            f"{_usd(lc.allocated(cur['key']))} com os épicos"
        )
    if cur.get("facts"):
        lines.append(f"• Fatos que você trouxe: {clip(cur['facts'], 240)}")
    prog = lc.progress()
    if prog is not None and prog.total:
        lines.append(
            f"• Progresso: {prog.done} de {_n(prog.total, 'card', 'cards')} dos épicos "
            f"entregues ({prog.percent}%)"
        )
    nxt = lc.next_phase()
    if nxt is not None:
        lines.append(f"• Próxima fase: {nxt['name']}")
    return "\n".join(lines)


def _epics_block(lc: Any, cur: dict[str, Any] | None, rows: list[dict[str, Any]]) -> str:
    epics = lc.phase_epics(open_only=True)
    if not epics:
        return (
            "Épicos: nenhum ainda. O Product Manager propõe os épicos da fase no painel do "
            "produto, e você decide quais criar."
        )
    lines = ["Épicos"]
    for e in epics[:8]:
        cards = [r for r in rows if r.get("epic_id") == e["id"] and r["stage"] != Stage.CANCELLED]
        done = sum(1 for r in cards if r["stage"] == Stage.DONE)
        waiting = sum(1 for r in cards if r["stage"] == Stage.BACKLOG)
        line = f"• {clip(e['name'], 60)}: " + (
            f"{done} de {_n(len(cards), 'card entregue', 'cards entregues')}"
            if cards
            else "ainda sem cards"
        )
        if waiting:
            line += f", {waiting} no backlog"
        if e["status"] != "running":
            line += f" ({EPIC_LANE[e['status']]})"
        if e.get("metric"):
            line += f" · métrica: {clip(e['metric'], 300)}"
        lines.append(line)
    if len(epics) > 8:
        lines.append(f"• e mais {len(epics) - 8}")
    if orphans := lc.orphans():
        lines.append(
            f"• {_n(len(orphans), 'card', 'cards')} no backlog sem épico decidido: o Product "
            "Owner propõe onde cada um entra na limpeza do backlog"
        )
    if lc.epics(status="running"):
        share = round(100 * lc.epic_share())
        lines.append(f"• Meta do sprint: pelo menos {share}% dos cards nos épicos em andamento")
    return "\n".join(lines)


def _challenges_block(
    ctx: EngineContext, cur: dict[str, Any] | None, rows: list[dict[str, Any]]
) -> str:
    """What asks for the founder's attention at the product's level. The stories waiting for an
    answer are the Product Owner's summary, which follows; here only what no card shows."""
    from loompa.engine.line import line_card

    lines: list[str] = []
    line = line_card(ctx)
    if line:
        lines.append(f"• A versão principal está com testes falhando; o card {line} corrige.")
    pending = [
        m for m in ctx.store.list_messages(ctx.slug, status="pending") if m.requires_action
    ]
    if pending:
        lines.append(
            f"• {_n(len(pending), 'decisão espera', 'decisões esperam')} você na Caixa de Entrada."
        )
    findings = sum(1 for r in rows if r["stage"] == Stage.BACKLOG and r.get("origin") == "kaizen")
    if findings:
        lines.append(
            f"• {_n(findings, 'achado da fábrica espera', 'achados da fábrica esperam')} um "
            "sprint no backlog."
        )
    if cur is not None and not (cur.get("exit_criterion") or "").strip():
        lines.append(
            "• A fase não tem critério de saída: sem ele não dá para saber quando avançar."
        )
    try:
        budget = ctx.tracker.status()
    except Exception:  # noqa: BLE001 - the opening never fails on the finance numbers
        budget = None
    if budget is not None and budget.cap_usd and budget.warn:
        lines.append(
            f"• O gasto do período está em {round(100 * budget.fraction)}% do teto "
            f"({_usd(budget.period_cost_usd)} de {_usd(budget.cap_usd)})."
        )
    report = _last_report(ctx)
    if report is not None:
        t = report.get("totals") or {}
        rework, blocks = int(t.get("rework") or 0), int(t.get("blocks") or 0)
        if rework or blocks:
            sid = (report.get("sprint") or {}).get("id", "")
            parts = [
                p
                for p in (
                    _n(rework, "retrabalho", "retrabalhos") if rework else "",
                    _n(blocks, "parada", "paradas") if blocks else "",
                )
                if p
            ]
            lines.append(f"• No {sid}: {' e '.join(parts)}.")
    if not lines:
        lines.append("• Nada pedindo atenção agora.")
    return "Desafios\n" + "\n".join(lines)


def _last_report(ctx: EngineContext) -> dict[str, Any] | None:
    from loompa import sprint_report
    from loompa.sprints import SprintBoard, SprintStatus

    board = SprintBoard(ctx.store, ctx.slug)
    closed = [s for s in board.sprints(SprintStatus.CLOSED) if s.closed_at]
    if not closed:
        return None
    last = max(closed, key=lambda s: s.closed_at or "")
    return sprint_report.load(ctx.factory.paths.reports, last.id)


def _numbers_block(ctx: EngineContext, rows: list[dict[str, Any]]) -> str:
    lines = ["Números"]
    report = _last_report(ctx)
    if report is not None:
        t = report.get("totals") or {}
        sid = (report.get("sprint") or {}).get("id", "")
        # every story the sprint had, the ones that joined it too: "11 of 11" hid SP-022's
        # cancelled twelfth (finding 57)
        total = int(t.get("stories") or t.get("planned") or 0)
        line = f"• Último sprint ({sid}): {int(t.get('delivered') or 0)} de {total} entregues"
        gone = int(t.get("cancelled") or 0) + int(t.get("withdrawn") or 0)
        if gone:
            line += f" ({gone} {'cancelada ou retirada' if gone == 1 else 'canceladas ou retiradas'})"
        if t.get("cost_usd") is not None:
            line += f", {_usd(float(t['cost_usd']))}"
        if t.get("duration_s"):
            line += f", {_hours(float(t['duration_s']))}"
        if t.get("founder_wait_s"):
            line += f" ({_hours(float(t['founder_wait_s']))} esperando você)"
        lines.append(line + ".")
    since = (datetime.now(UTC) - timedelta(days=30)).isoformat()
    done = sum(1 for r in rows if r["stage"] == Stage.DONE and (r.get("updated_at") or "") >= since)
    lines.append(f"• Entregas nos últimos 30 dias: {done}.")
    try:
        budget = ctx.tracker.status()
    except Exception:  # noqa: BLE001
        budget = None
    if budget is not None:
        from loompa.finance import period_start_iso

        start = datetime.fromisoformat(period_start_iso(budget.period)).astimezone()
        spent = (
            f"• Gasto {'neste mês' if budget.period == 'monthly' else 'nesta semana'} "
            f"(desde {start:%d/%m}): {_usd(budget.period_cost_usd)}"
        )
        lines.append(spent + (f" de {_usd(budget.cap_usd)}." if budget.cap_usd else "."))
    return "\n".join(lines)


# ------------------------------------------------------------- readiness signals

_PATH = re.compile(r"(?<![\w./-])((?:[\w-]+/)+[\w.-]+\.[A-Za-z]{1,5}|[\w-]+\.(?:py|js|ts|tsx|jsx|css|html|json|md|yaml|yml|toml|sql))(?![\w/])")


def _named_files(text: str) -> list[str]:
    return list(dict.fromkeys(m.group(1) for m in _PATH.finditer(text or "")))


def _known(root: Path, name: str, basenames: set[str]) -> bool:
    if "/" in name:
        return (root / name).exists()
    return name in basenames


def _cited_screens(root: Path, sid: str, text: str, rows: dict[str, Any]) -> list[str]:
    """The real state of the screens a card cites: the Product Owner said S-073 "waits for SX-002
    to be approved" when SX-002 had been approved already (SP-022, finding 32)."""
    from loompa.design import approved_manifest
    from loompa.design.approved import cited

    out = []
    for other in cited(text, sid):
        data = approved_manifest(root, other)
        if data:
            open_ = len((data.get("review") or {}).get("problems") or [])
            out.append(
                f"cites {other}, whose screens are approved"
                + (f" ({open_} known defects to fix)" if open_ else "")
            )
        elif (rows.get(other) or {}).get("state", {}).get("kind") == "design":
            out.append(f"cites {other}, whose screens are not approved yet")
    return out


def readiness_signals(ctx: EngineContext, card_ids: list[str]) -> str:
    """Per waiting card, what the code already knows about its readiness (ADR-0062 §4), as the
    Product Owner reads it. Cards with nothing to say are left out."""
    from loompa.dependencies import deps_of, rows_by_id

    rows = rows_by_id(ctx.store, ctx.slug)
    root = ctx.root
    import subprocess

    try:  # the product's own files, never its installed dependencies
        tracked = subprocess.run(
            ["git", "ls-files"], cwd=root, capture_output=True, text=True, timeout=20
        ).stdout.splitlines()
    except (OSError, subprocess.SubprocessError):
        tracked = []
    basenames = {Path(t).name for t in tracked}
    # the factory's findings tied to a card: the one it was filed from, and any met while it was
    # built before
    found: dict[str, list[str]] = {}
    wanted = set(card_ids)
    for ln in ctx.store.list_learnings():
        source, created = ln.get("story_id") or "", ln.get("created_story_id") or ""
        if created in wanted and source:
            src = rows.get(source)
            found.setdefault(created, []).append(
                f"filed from a finding in {source}" + (f", now {src['stage']}" if src else "")
            )
        elif source in wanted and created != source:
            found.setdefault(source, []).append(f"finding met while built: {clip(ln['title'], 120)}")
    lines: list[str] = []
    for sid in card_ids:
        row = rows.get(sid)
        if row is None:
            continue
        notes: list[str] = []
        for dep in deps_of(row):
            d = rows.get(dep)
            stage = (d or {}).get("stage", "missing")
            if stage == Stage.DONE:
                continue
            what = {
                Stage.BACKLOG: "waits in the backlog (pick it too)",
                Stage.CANCELLED: "was cancelled",
                "missing": "does not exist",
            }.get(stage, f"is still in {stage}")
            notes.append(f"depends on {dep}, which {what}")
        state = row.get("state") or {}
        extra = state.get("extra") or {}
        history = [h for h in state.get("failure_history") or [] if str(h).strip()]
        if history:
            notes.append(f"an earlier attempt failed: {clip(str(history[-1]), 200)}")
        elif state.get("spec_ready") or state.get("commits"):
            notes.append("was started before and came back to the backlog")
        if extra.get(RESTART_OF_KEY):
            notes.append(f"starts over {extra[RESTART_OF_KEY]}, which did not finish")
        text = f"{row.get('title', '')}\n{row.get('description', '')}"
        gone = [f for f in _named_files(text) if not _known(root, f, basenames)] if tracked else []
        if gone:
            notes.append("names files that do not exist today: " + ", ".join(gone[:4]))
        for f in found.get(sid, [])[:2]:
            notes.append(f)
        notes += _cited_screens(root, sid, text, rows)
        if notes:
            lines.append(f"- {sid}: " + "; ".join(notes))
    if not lines:
        return ""
    return (
        "## Readiness signals (measured in code; the plan reads the code later)\n"
        + "\n".join(lines[:40])
        + "\n\n"
    )
