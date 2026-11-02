"""Wonka investigates the symptoms that keep coming back (ADR-0075 §4, §5).

The scan at a sprint's close measures symptoms; most come and go. A symptom of this factory seen
in its last three scans in a row, still open and with no cause on file, is recurrent: Wonka reads
it, with Loompa's own source, and says what in the factory causes it. One session reads up to
five, the costliest first, within the hub's budget for Wonka (one for every factory, per week or
month). Past it the symptoms wait in the hub's queue; one that shows up again while waiting asks
the founder, in every factory's inbox and once a period, whether to run anyway or wait for the
reset, when the queue runs by itself.

A cause found goes to factory health linked to its symptoms, and to every inbox when it is new;
an investigation that found only "normal" or "unclear" tells only the factory that asked.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from loompa.comms import FounderAnswer, FounderMessage, MessageKind, Option
from loompa.finance.tracker import (
    REVIEW_SOURCE,
    cost_source_scope,
    live_scope,
    period_start_iso,
)
from loompa.store import now_iso

log = logging.getLogger(__name__)

RECUR_SCANS = 3  # this factory's latest scans in a row that saw the symptom
INVESTIGATE_MAX = 5  # symptoms one session reads, the costliest first; the rest wait their turn
INVESTIGATE_USD = (
    0.40  # one session, an estimate: the gate before the call (the ledger keeps the real)
)
NORMAL_GROWTH = 1.5  # a symptom judged "normal" is read again only past this times its rate then
BUDGET_NOTE = "wonka.budget"
RUN, WAIT = "wonka_run", "wonka_wait"
SEVERITY_RANK = {"high": 0, "medium": 1, "low": 2}
# Sessions over the recurrent symptoms run beside everything else, a sprint's close included
# (tamagotchi SP-037, 02/11: awaited inside the close, one held the report and the line for 25
# minutes). The symptoms a session is reading are kept out of the next one until it ends, so two
# sessions at once never read the same symptom.
_SESSIONS: dict[str, set[asyncio.Task]] = {}  # per factory: the panel runs several in one process
_READING: set[str] = set()


def _book() -> Any:
    from loompa.factory_health import hub_book

    return hub_book()


def _budget() -> Any:
    from loompa.config.store import ConfigStore

    return ConfigStore().wonka_budget()


def room() -> tuple[Any, float]:
    """The hub's budget for Wonka and what every factory spent of it in this period."""
    budget = _budget()
    return budget, _book().wonka_spent(period_start_iso(budget.period))


def _cost(row: dict[str, Any]) -> tuple[Any, ...]:
    impact = row.get("impact") or {}
    return (
        SEVERITY_RANK.get(row.get("severity"), 3),
        -float(impact.get("usd") or 0),
        -float(impact.get("minutes") or 0),
        -float(impact.get("calls") or 0),
    )


def recurrent(slug: str) -> list[dict[str, Any]]:
    """This factory's symptoms Wonka should read now, the costliest first (ADR-0075 §4)."""
    book = _book()
    out = []
    for row in book.findings(status="open", factory=slug):
        if row["signal"] == "wonka" or row.get("cause"):
            continue  # a cause, or a symptom whose cause is already on file
        judged = row.get("judged") or ""
        streak, rate = book.streak(
            row["signature"], slug, after=row.get("judged_at") or "" if judged else ""
        )
        if streak < RECUR_SCANS:
            continue
        if judged == "normal" and rate <= NORMAL_GROWTH * float(row.get("judged_rate") or 0):
            continue  # the factory works as designed and it did not grow
        out.append({**row, "rate": rate})
    return sorted(out, key=_cost)


def live_channel(sprint_id: str | None) -> str:
    """The panel's live channel of a session's calls: they belong to no story."""
    return f"wonka:{sprint_id or 'hub'}"


def story_readings(ctx: Any, sprint_id: str | None) -> list[dict[str, Any]]:
    """Wonka's readings of this sprint's stories: the story, the cause it named (if any) and
    what it concluded."""
    if not sprint_id:
        return []
    from loompa.triage import WONKA_READ

    return [
        {"story": e.get("story_id") or "", **e["payload"]}
        for e in ctx.store.events_of_type(ctx.slug, WONKA_READ, limit=500)
        if e["payload"].get("sprint_id") == sprint_id
    ]


def link_read_stories(ctx: Any, sprint_id: str | None) -> list[str]:
    """A symptom of the scan whose stories a reading of this sprint already explained, each to
    the same open cause, is linked to it: the close does not read the same defect again (plan,
    Wonka flow §1). A symptom spread over stories with different causes, or none, stays."""
    book = _book()
    open_causes = {r["signature"] for r in book.causes(("open",))}
    cause_of: dict[str, set[str]] = {}
    for r in story_readings(ctx, sprint_id):
        if r.get("finding") in open_causes and r["story"]:
            cause_of.setdefault(r["story"], set()).add(r["finding"])
    if not cause_of:
        return []
    linked = []
    for row in book.findings(status="open", factory=ctx.slug):
        stories = list(row.get("stories") or [])
        if row["signal"] == "wonka" or row.get("cause") or not stories:
            continue
        if not all(s in cause_of for s in stories):
            continue
        causes = set().union(*(cause_of[s] for s in stories))
        if len(causes) == 1:
            book.link(row["signature"], next(iter(causes)))
            linked.append(row["signature"])
    if linked:
        ctx.emit("wonka.linked", sprint_id=sprint_id, symptoms=linked)
    return linked


def _readings_block(readings: list[dict[str, Any]]) -> str:
    from loompa.comms.executive import clip

    lines = ["## What Wonka's readings of this sprint's stories concluded"]
    for r in readings:
        got = r.get("reading") or {}
        lines.append(
            f"- {r['story']}: verdict {got.get('verdict') or r.get('verdict') or '?'}"
            + (f", cause {r['finding']}" if r.get("finding") else "")
            + (f" (same reading as {r['reused_from']})" if r.get("reused_from") else "")
            + (f". {clip(got.get('opinion') or '', 400)}" if got.get("opinion") else "")
        )
    return "\n".join(lines)


def evidence(
    slug: str, rows: list[dict[str, Any]], readings: list[dict[str, Any]] | None = None
) -> str:
    """What Wonka reads besides Loompa's source: each symptom as the scans measured it, and what
    the readings of this sprint's stories already concluded, so the session starts from it."""
    import json

    from loompa.agents.wonka import known_faults
    from loompa.comms.executive import clip

    book = _book()
    parts = [f"# Factory {slug}\n\n## Recurring symptoms"]
    for r in rows:
        trend = ", ".join(
            f"{where} {'-' if rate is None else f'{rate:.0%}'}"
            for where, rate in book.rates(r["signature"], slug)
        )
        lines = [
            f"### {r['signature']}",
            f"- what: {r['title']}. {clip(r['detail'], 600)}",
            f"- area: {r['area']} · severity: {r['severity']}",
            f"- impact in the last scan: {json.dumps(r.get('impact') or {})}",
            f"- rate per scan (share of the sprint's stories), oldest first: {trend}",
        ]
        if r.get("stories"):
            lines.append(f"- stories: {', '.join(r['stories'][:8])}")
        for ev in (r.get("evidence") or [])[:5]:
            lines.append(f"- evidence: {clip(json.dumps(ev, ensure_ascii=False), 300)}")
        if r.get("hypothesis"):
            lines.append(f"- an earlier guess, written without the code: {r['hypothesis']}")
        if r.get("judged"):
            lines.append(
                f"- judged {r['judged']} on {str(r.get('judged_at'))[:10]}"
                + (f": {clip(r['judged_why'], 400)}" if r.get("judged_why") else "")
            )
        parts.append("\n".join(lines))
    if readings:
        parts.append(_readings_block(readings))
    parts.append(known_faults())
    return "\n\n".join(parts)


async def investigate(
    ctx: Any, rows: list[dict[str, Any]], *, kind: str, sprint_id: str | None = None
) -> dict[str, Any] | None:
    """One Wonka session over up to `INVESTIGATE_MAX` symptoms of this factory: causes linked
    to their symptoms, verdicts kept, the cost charged to the hub's budget, the founder told."""
    from loompa.agents.wonka import WonkaAgent
    from loompa.agents.wonka import investigate as read
    from loompa.factory_health import Finding

    book = _book()
    batch = rows[:INVESTIGATE_MAX]
    before = ctx.store.factory_review_cost(ctx.slug)
    # the panel's Wonka bar shows the session while it reads, as it shows a story's reading:
    # at a sprint's close it ran for 25 minutes with nothing on the screen (SP-037, 02/11)
    channel = live_channel(sprint_id)
    ctx.emit(
        "wonka.started",
        sprint_id=sprint_id,
        kind=kind,
        symptoms=[str(r.get("title") or r["signature"])[:120] for r in batch],
        signatures=[r["signature"] for r in batch],
        cost_before=before,
        live=channel,
    )
    try:
        with cost_source_scope(REVIEW_SOURCE), live_scope(channel):
            result = await read(
                WonkaAgent(ctx), evidence(ctx.slug, batch, story_readings(ctx, sprint_id))
            )
    except BaseException as exc:
        ctx.emit("wonka.failed", sprint_id=sprint_id, error=type(exc).__name__)
        raise
    cost = ctx.store.factory_review_cost(ctx.slug) - before
    book.charge_wonka(ctx.slug, cost if cost > 0 else INVESTIGATE_USD, kind, sprint_id=sprint_id)
    sigs = [r["signature"] for r in batch]
    book.dequeue(ctx.slug, sigs)
    if result is None:
        ctx.emit("wonka.investigated", sprint_id=sprint_id, symptoms=sigs, failed=True)
        ctx.emit("wonka.failed", sprint_id=sprint_id, error="no answer")
        return None
    on_file = book.causes(("open", "resolved", "dismissed", "vanished"))
    known = {r["signature"] for r in on_file}
    dismissed = {r["signature"] for r in on_file if r["status"] == "dismissed"}
    by_sig = {r["signature"]: r for r in batch}
    new: dict[str, dict[str, Any]] = {}
    others: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for item in result["items"]:
        row = by_sig.get(item["symptom"])
        if row is None:
            continue  # a signature it was not given
        book.judge(row["signature"], item["verdict"], float(row.get("rate") or 0), item["why"])
        cause = item.get("cause")
        if item["verdict"] != "factory" or cause is None:
            others.append((row, item))
            continue
        sig = book.remember(
            ctx.slug,
            Finding(
                signal="wonka",
                key=f"{cause['area']}:{cause['title']}",
                title=cause["title"],
                detail=cause["detail"] or item["why"],
                area=cause["area"],
                severity=cause["severity"],
                stories=list(row.get("stories") or [])[:8],
                evidence=[
                    {"origin": "recurrence", "symptom": row["signature"], "sprint": sprint_id}
                ],
                provisional=True,
            ),
            sprint_id=sprint_id,
            hypothesis=item["why"],
            fix=cause["fix"],
            same_as=cause["same_as"],
        )
        if sig in dismissed:
            others.append((row, {**item, "verdict": "unclear"}))
            continue  # a cause a session refuted in the code: the symptom stays unexplained
        book.link(row["signature"], sig)
        if sig not in known:
            new.setdefault(sig, {**cause, "signature": sig})
    ctx.emit(
        "wonka.investigated",
        sprint_id=sprint_id,
        symptoms=sigs,
        causes=sorted(new),
        cost_usd=round(cost, 6),
        kind=kind,
    )
    ctx.emit(
        "wonka.finished",
        sprint_id=sprint_id,
        verdict="factory" if new else "normal",
        causes=len(new),
        cost_usd=round(cost, 6),
        # the conclusions, for the bar's details
        summary=result.get("summary") or "",
        items=[
            {
                "symptom": str(by_sig[i["symptom"]].get("title") or i["symptom"])[:160],
                "verdict": i["verdict"],
                "why": i["why"],
                "cause": (i.get("cause") or {}).get("title") or "",
            }
            for i in result["items"]
            if i["symptom"] in by_sig
        ],
    )
    _tell(ctx, sprint_id, list(new.values()), others, result.get("summary") or "")
    return result


def _tell(
    ctx: Any,
    sprint_id: str | None,
    faults: list[dict[str, Any]],
    others: list[tuple[dict[str, Any], dict[str, Any]]],
    summary: str,
) -> None:
    """New faults to every inbox; nothing but normal or unclear to this factory alone."""
    from loompa.engine.graph import share_fault

    where = (
        f"os sintomas que se repetem até o {sprint_id}"
        if sprint_id
        else "os sintomas que se repetem"
    )
    if faults:
        share_fault(ctx, faults, where=where)
        return
    if not others:
        return  # every symptom pointed at a cause already on file
    verdict = {"normal": "funciona como previsto", "unclear": "sem conclusão ainda"}
    lines = "\n".join(
        f"• {row['title']}: {verdict.get(item['verdict'], item['verdict'])}."
        + (f" {item['why']}" if item.get("why") else "")
        for row, item in others
    )
    ctx.inbox(
        FounderMessage(
            kind=MessageKind.INFO,
            sender="Wonka",
            title="Revisão dos sintomas da fábrica",
            context=(
                f"O Wonka investigou {where}:\n{lines}"
                + (f"\n\n{summary}" if summary else "")
                + "\n\n• Nenhum defeito novo no código do Loompa."
            ),
            sprint_id=sprint_id,
            allow_free_text=False,
        )
    )


def _renews(period: str) -> str:
    """The day the budget renews, as the founder reads it."""
    start = datetime.fromisoformat(period_start_iso(period))
    if period == "monthly":
        nxt = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
    else:
        nxt = start + timedelta(days=7)
    return nxt.astimezone().strftime("%d/%m")


def overview(slug: str | None = None) -> dict[str, Any]:
    """Everything about Wonka the panel shows (ADR-0075), one for every factory: the budget and
    what was spent of it, by factory and kind, the latest readings, the queue, and what the next
    close of each factory would read."""
    from loompa.config.store import ConfigStore

    book = _book()
    budget, spent = room()
    start = period_start_iso(budget.period)
    registry = ConfigStore().load()
    names = {f.slug: f.name for f in registry.factories}
    ledger = book.wonka_ledger(start)
    by_factory: dict[str, float] = {}
    by_kind: dict[str, float] = {}
    for r in ledger:
        by_factory[r["factory"]] = by_factory.get(r["factory"], 0.0) + float(r["usd"])
        by_kind[r["kind"]] = by_kind.get(r["kind"], 0.0) + float(r["usd"])
    upcoming = []
    for ref in registry.factories:
        if not (ref.path / ".loompa" / "config.yaml").is_file():
            continue
        rows = recurrent(ref.slug)
        if rows:
            upcoming.append(
                {
                    "factory": ref.slug,
                    "name": ref.name,
                    "symptoms": [
                        {
                            "signature": r["signature"],
                            "title": r["title"],
                            "severity": r["severity"],
                        }
                        for r in rows[:INVESTIGATE_MAX]
                    ],
                    "more": max(0, len(rows) - INVESTIGATE_MAX),
                }
            )
    return {
        "budget": budget.model_dump(),
        "spent": round(spent, 4),
        "left": round(max(0.0, budget.usd - spent), 4),
        "renews": _renews(budget.period),
        "by_factory": [
            {"factory": k, "name": names.get(k, k), "usd": round(v, 4)}
            for k, v in sorted(by_factory.items(), key=lambda kv: -kv[1])
        ],
        "by_kind": {k: round(v, 4) for k, v in by_kind.items()},
        "recent": [
            {**r, "name": names.get(r["factory"], r["factory"])}
            for r in book.wonka_ledger(limit=15)
        ],
        "queue": [{**q, "name": names.get(q["factory"], q["factory"])} for q in book.queued()],
        "upcoming": upcoming,
        "causes_open": len(book.causes()),
        "models": [_slot(c) for c in registry.wonka_models],
        "fallback": [],  # the panel fills it with one factory's engineering tier 1
        "estimates": {"stop": _stop_usd(), "investigation": INVESTIGATE_USD},
        "rules": {"recur_scans": RECUR_SCANS, "per_session": INVESTIGATE_MAX},
    }


CONFIRM_SCANS = 2  # scans after a fix, in every factory the symptoms showed in, to confirm it
TODO, DONE = ("open", "failed"), ("measuring", "confirmed", "fixed")


def _origin(ev: dict[str, Any]) -> str:
    """Where a cause came from: a story's stop, the founder's request, or recurring symptoms
    (a cause filed before ADR-0075 §1 said it by its evidence)."""
    if ev.get("origin"):
        return str(ev["origin"])
    return "recurrence" if ev.get("symptom") else "stop" if ev.get("story") else ""


def _defect_state(book: Any, cause: dict[str, Any], linked: list[dict[str, Any]]) -> str:
    """open · failed (fixed, and its symptoms came back at the same rate) · measuring (fixed,
    waiting for the scans) · confirmed (the symptoms stayed down) · fixed (nothing to measure:
    it came from a stop) · dismissed (not a defect)."""
    status, effect = cause["status"], str(cause.get("effect") or "")
    if status == "dismissed":
        return "dismissed"
    if status == "open":
        return "failed" if ">" in effect else "open"
    if not linked:
        return "fixed"
    factories = {f for s in linked for f in s["factories"]}
    after = min((book.scans_after(f, cause["resolved_at"]) for f in factories), default=0)
    return "confirmed" if after >= CONFIRM_SCANS else "measuring"


def _symptom_view(book: Any, s: dict[str, Any]) -> dict[str, Any]:
    keep = (
        "signature",
        "signal",
        "area",
        "severity",
        "title",
        "detail",
        "status",
        "effect",
        "factories",
        "impact",
        "evidence",
        "stories",
        "resolved_commit",
        "resolved_at",
        "judged",
        "judged_why",
        "judged_at",
        "hypothesis",
        "hypothesis_at",
        "provisional",
        "seen_in",
        "cause",
        "trend",
    )
    out = {k: s.get(k) for k in keep}
    out["rates"] = {f: book.rates(s["signature"], f) for f in s["factories"]}
    return out


def defects(which: str = "todo") -> list[dict[str, Any]]:
    """Wonka's causes for the Defeitos tab (ADR-0075): from a story's stop, the founder's
    request or recurring symptoms, each with where it came from, the symptoms it explains and
    their rate per scan, and its state. `which`: todo (to fix), done (fixed) or all."""
    book = _book()
    rows = book.findings(status=None)
    out = []
    for r in rows:
        if r["signal"] != "wonka":
            continue
        linked = [s for s in rows if s.get("cause") == r["signature"]]
        state = _defect_state(book, r, linked)
        if (which == "todo" and state not in TODO) or (which == "done" and state not in DONE):
            continue
        origins = []
        for sg in book.sightings(r["signature"]):
            for ev in sg["evidence"]:
                origins.append(
                    {
                        "origin": _origin(ev),
                        "factory": sg["factory"],
                        "story": ev.get("story"),
                        "sprint": ev.get("sprint") or sg["sprint_id"],
                        "symptom": ev.get("symptom"),
                        "at": sg["at"],
                    }
                )
        out.append(
            {
                **{
                    k: r.get(k)
                    for k in (
                        "signature",
                        "area",
                        "severity",
                        "title",
                        "detail",
                        "status",
                        "effect",
                        "hypothesis",
                        "fix",
                        "resolved_commit",
                        "resolved_at",
                        "first_seen",
                        "last_seen",
                        "factories",
                    )
                },
                "state": state,
                "origins": origins,
                "symptoms": [_symptom_view(book, s) for s in linked],
            }
        )
    rank = {"failed": 0, "open": 1, "measuring": 2, "fixed": 3, "confirmed": 4, "dismissed": 5}
    return sorted(
        out,
        key=lambda d: (rank.get(d["state"], 9), SEVERITY_RANK.get(d["severity"], 3)),
    )


def symptoms(which: str = "open") -> list[dict[str, Any]]:
    """The scans' symptoms for the Sintomas tab (ADR-0075), each with its stage: observing (1
    or 2 scans in a row), recurrent (Wonka reads it at the next close), analyzed (Wonka found it
    normal or could not say), explained (a cause on file covers it), or what became of it."""
    from loompa.config.store import ConfigStore

    book = _book()
    due = {
        r["signature"]
        for ref in ConfigStore().load().factories
        if (ref.path / ".loompa" / "config.yaml").is_file()
        for r in recurrent(ref.slug)
    }
    out = []
    for r in book.findings(status=None if which == "all" else "open"):
        if r["signal"] == "wonka":
            continue
        if which == "open" and r.get("cause"):
            continue  # it is shown under its cause, in Defeitos
        if r["status"] != "open":
            stage = r["status"]
        elif r.get("cause"):
            stage = "explained"
        elif r["signature"] in due:
            stage = "recurrent"
        elif r.get("judged"):
            stage = "analyzed"
        else:
            stage = "observing"
        streak = max((book.streak(r["signature"], f)[0] for f in r["factories"]), default=0)
        out.append({**_symptom_view(book, r), "stage": stage, "streak": streak})
    rank = {"recurrent": 0, "observing": 1, "analyzed": 2, "explained": 3}
    return sorted(
        out,
        key=lambda s: (rank.get(s["stage"], 4), SEVERITY_RANK.get(s["severity"], 3), -s["streak"]),
    )


def _slot(c: Any) -> dict[str, str]:
    """A model of Wonka's list as the panel edits it: provider and model, and its effort and
    route only when set (the same slot a cluster's tier has)."""
    out = {"provider": c.provider, "model": c.model}
    for key in ("reasoning_effort", "effort_mode", "route"):
        if getattr(c, key, ""):
            out[key] = getattr(c, key)
    return out


def _stop_usd() -> float:
    from loompa.triage import WONKA_CALL_USD

    return WONKA_CALL_USD


def _usd(v: float) -> str:
    return f"US$ {v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def budget_note(ctx: Any) -> None:
    """The budget ran out and a waiting symptom showed up again (ADR-0075 §5): one note a
    period, in every inbox; a later repeat rewords it."""
    from loompa.config.store import ConfigStore
    from loompa.hub_notes import broadcast, reword
    from loompa.triage import period_key

    book = _book()
    budget, spent = room()
    period = period_key(now_iso(), budget.period)
    names = {f.slug: f.name for f in ConfigStore().load().factories}
    waiting = book.queued()
    lines = "\n".join(
        f"• {names.get(q['factory'], q['factory'])}: {q['title']}" for q in waiting[:10]
    )
    renews = _renews(budget.period)
    text = (
        f"O saldo do Wonka para todas as fábricas ({_usd(budget.usd)} por "
        f"{'mês' if budget.period == 'monthly' else 'semana'}) acabou: {_usd(spent)} gastos. "
        f"Estes sintomas se repetem há {RECUR_SCANS} sprints ou mais e esperam a investigação:\n"
        f"{lines}\n\n"
        f"• Esperar: o Wonka investiga todos quando o saldo renovar, em {renews}.\n"
        f"• Rodar mesmo assim: cerca de {_usd(INVESTIGATE_USD)} por fábrica, além do saldo."
    )
    existing = book.hub_note(BUDGET_NOTE, period)
    if existing is not None:
        reword(ctx, existing, text)  # answered already: the founder decided for this period
        return
    msg = broadcast(
        ctx,
        FounderMessage(
            kind=MessageKind.DECISION,
            sender="Wonka",
            title="Saldo do Wonka acabou",
            context=text,
            options=[
                Option(
                    key=WAIT,
                    label=f"Esperar o saldo renovar em {renews}",
                    description="Segue a regra do saldo; a investigação roda sozinha na renovação.",
                    recommended=True,
                ),
                Option(
                    key=RUN,
                    label="Rodar mesmo assim",
                    description="Investiga agora os sintomas que esperam, além do saldo.",
                ),
            ],
            allow_free_text=False,
        ),
    )
    book.keep_hub_note(msg.id, BUDGET_NOTE, period)


def start_session(ctx: Any, sprint_id: str | None) -> asyncio.Task:
    """`after_scan` as its own task: nothing waits for it, not even the close that started it."""

    async def run() -> None:
        try:
            await after_scan(ctx, sprint_id)
        except Exception:  # noqa: BLE001 - a session that fails leaves its symptoms for the next
            log.exception("Wonka could not investigate the symptoms of %s", sprint_id)

    task = asyncio.create_task(run(), name=f"wonka:{ctx.slug}:{sprint_id or ''}")
    mine = _SESSIONS.setdefault(ctx.slug, set())
    mine.add(task)
    task.add_done_callback(mine.discard)
    return task


def sessions(slug: str) -> set[asyncio.Task]:
    """This factory's sessions still reading: a run that ends on its own waits for them, a stop
    cancels them."""
    return {t for t in _SESSIONS.get(slug, ()) if not t.done()}


async def after_scan(ctx: Any, sprint_id: str | None) -> None:
    """At a sprint's close, after the scan: read the recurrent symptoms, or queue them."""
    book = _book()
    link_read_stories(ctx, sprint_id)
    rows = [r for r in recurrent(ctx.slug) if r["signature"] not in _READING]
    waiting = {q["signature"] for q in book.queued(ctx.slug)} - _READING
    if not rows and not waiting:
        return
    budget, spent = room()
    if spent + INVESTIGATE_USD > budget.usd:
        repeated = book.enqueue(ctx.slug, [r["signature"] for r in rows])
        if repeated:
            budget_note(ctx)
        return
    picked = {r["signature"] for r in rows}
    extra = [
        r
        for r in book.findings(status="open", factory=ctx.slug)
        if r["signature"] in waiting - picked
    ]
    batch = (rows + extra)[:INVESTIGATE_MAX]
    mine = {r["signature"] for r in batch} - _READING
    _READING.update(mine)
    try:
        await investigate(ctx, batch, kind="recurrence", sprint_id=sprint_id)
    finally:
        _READING.difference_update(mine)
    _withdraw_old_notes(ctx)


async def run_waiting(
    ctx: Any | None, *, kind: str, open_ctx: Callable[[str], Any] | None = None
) -> int:
    """The queue, every factory's symptoms in turn, each with its own factory's context: `ctx`
    for its own, `open_ctx` (the panel's) or a context opened here for the others. Returns how
    many sessions ran."""
    book = _book()
    by_factory: dict[str, list[str]] = {}
    for q in book.queued():
        by_factory.setdefault(q["factory"], []).append(q["signature"])
    ran = 0
    for slug, sigs in by_factory.items():
        if kind != "extra":
            budget, spent = room()
            if spent + INVESTIGATE_USD > budget.usd:
                break
        rows = [r for r in book.findings(status="open", factory=slug) if r["signature"] in sigs]
        if not rows:
            book.dequeue(slug, sigs)  # fixed or gone meanwhile
            continue
        own = None
        try:
            if ctx is not None and slug == ctx.slug:
                fctx = ctx
            elif open_ctx is not None:
                fctx = open_ctx(slug)
            else:
                own = fctx = _open(slug)
            if fctx is None:
                continue
            for r in rows:
                r.setdefault("rate", book.streak(r["signature"], slug)[1])
            await investigate(fctx, sorted(rows, key=_cost), kind=kind)
            ran += 1
        except Exception:  # noqa: BLE001 - one factory's failure never keeps the others' turn
            log.exception("Wonka could not investigate the queue of %s", slug)
        finally:
            if own is not None:
                await own.aclose()
    return ran


def _open(slug: str) -> Any:
    from loompa.config.store import ConfigStore
    from loompa.engine import EngineContext
    from loompa.factory import Factory

    ref = ConfigStore().load().get(slug)
    if ref is None or not (ref.path / ".loompa" / "config.yaml").is_file():
        return None
    return EngineContext.build(Factory.open(ref.path))


def _withdraw_old_notes(ctx: Any) -> None:
    """A budget note still waiting from a period that renewed has nothing left to decide."""
    from loompa.triage import period_key

    if ctx is None:
        return
    budget = _budget()
    current = period_key(now_iso(), budget.period)
    book = _book()
    with book._lock, book._conn() as conn:  # noqa: SLF001
        rows = conn.execute(
            "SELECT id FROM hub_notes WHERE kind = ? AND period != ?", (BUDGET_NOTE, current)
        ).fetchall()
    for r in rows:
        ctx.store.withdraw_message(r["id"])


async def on_reset(*, ctx: Any | None = None, open_ctx: Callable[[str], Any] | None = None) -> int:
    """When the budget renewed and symptoms queued before it still wait: the queue runs by
    itself (the panel calls this every few minutes) and the old note is withdrawn."""
    book = _book()
    budget, spent = room()
    start = period_start_iso(budget.period)
    queued = book.queued()
    if not any(q["queued_at"] < start for q in queued) or spent + INVESTIGATE_USD > budget.usd:
        return 0
    first = queued[0]["factory"]
    ran = await run_waiting(ctx, kind="recurrence", open_ctx=open_ctx)
    with contextlib.suppress(Exception):  # any copy will do: withdrawing one withdraws all
        _withdraw_old_notes(ctx if ctx is not None else open_ctx(first) if open_ctx else None)
    return ran


def on_answer(ctx: Any, msg: FounderMessage, answer: FounderAnswer) -> Any:
    """ "Rodar mesmo assim" on the budget note: the queue runs now, past the budget, beside the
    reply. Returns the work, or None."""
    if answer.option_key != RUN or not msg.shared:
        return None
    return run_waiting(ctx, kind="extra")
