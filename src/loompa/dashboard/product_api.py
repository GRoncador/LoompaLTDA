"""The panel's product endpoints: phases, epics and the phase's progress (plan 16.3-16.7)."""

from __future__ import annotations

import json
import math
from datetime import datetime
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from loompa.factory_kind import KIND_LABEL, profile
from loompa.lifecycle import BOUNDED_PHASES, EPIC_LANE, PHASE_METRIC_HINT, Lifecycle
from loompa.store import now_iso


class PhaseBody(BaseModel):
    goal: str | None = None
    exit_criterion: str | None = None
    facts: str | None = None
    measure: str | None = None
    metric: str | None = None
    target: float | str | None = None  # "" clears it
    unit: str | None = None
    deadline: str | None = None  # bounded phases only (ADR-0069 §5)
    budget_usd: float | None = None


class ReadingBody(BaseModel):
    value: float
    note: str = ""


class GateBody(BaseModel):
    note: str = ""


class EpicBody(BaseModel):
    status: str | None = None
    name: str | None = None
    goal: str | None = None
    metric: str | None = None
    hypothesis: str | None = None
    done_when: str | None = None
    reach: str | None = None
    budget_usd: float | None = None
    deadline: str | None = None
    objective_id: str | None = None


class NewEpicBody(BaseModel):
    name: str
    goal: str = ""
    metric: str = ""
    hypothesis: str = ""
    done_when: str = ""


class OrderBody(BaseModel):
    ids: list[str]


class ObjectiveBody(BaseModel):
    title: str = ""
    key_results: str = ""
    status: str = ""


class SettingsBody(BaseModel):
    epic_wip: int | None = None
    portfolio_review_sprints: int | None = None
    epic_budget_alert: float | None = None
    epic_share: float | None = None
    facts_reminder_sprints: int | None = None
    phase_budget_alert: float | None = None


def product_view(ctx: Any) -> dict[str, Any]:
    lc = Lifecycle(ctx)
    phases = []
    for p in lc.phases():
        prog = lc.progress(p["key"])
        phases.append(
            {
                **p,
                "history": json.loads(p.get("history") or "[]"),
                "percent": prog.percent if prog else 0,
                "cards": prog.total if prog else 0,
                "bounded": p["key"] in BOUNDED_PHASES,
                "spent_usd": lc.phase_spent(p["key"]),
                "allocated_usd": lc.allocated(p["key"]),
                "readings": lc.readings(p["key"]),
                "metric_hint": PHASE_METRIC_HINT.get(p["key"], ""),
                "reached": lc.reached(p),
            }
        )
    stories = ctx.store.list_stories(ctx.slug)
    epics = []
    for e in lc.epics():
        mine = [s for s in stories if s.get("epic_id") == e["id"] and s["stage"] != "CANCELLED"]
        done = sum(1 for s in mine if s["stage"] == "DONE")
        spent = sum(float(s.get("cost_usd") or 0) for s in stories if s.get("epic_id") == e["id"])
        epics.append(
            {
                **e,
                "cards": len(mine),
                "done": done,
                "spent_usd": round(spent, 2),
                "over_budget": bool(e["budget_usd"]) and spent >= float(e["budget_usd"]),
                "lane": EPIC_LANE.get(e["status"], e["status"]),
            }
        )
    stalled = {e["id"] for e in lc.stalled()}
    for e in epics:
        e["stalled"] = e["id"] in stalled
    return {
        "objectives": lc.objectives(),
        "settings": ctx.config.product.model_dump(),
        "kind": ctx.config.factory.kind,
        "kind_label": KIND_LABEL[ctx.config.factory.kind],
        "discovery": profile(ctx.config).market_discovery,
        "phases": phases,
        "epics": epics,
    }


def _by_sprint(ctx: Any, cards: list[dict[str, Any]], since: str = "", until: str = "") -> list:
    """The cards' burn-up over the started sprints ending after `since` (and starting before
    `until`): at each sprint's end, the scope (cards that existed) and the cards done so far, the
    cards that sprint delivered, what they cost and their share of the sprint. A card counts in the
    last sprint it went through, and is done from that sprint's end (its `updated_at` moves with
    any later edit); a card cancelled since then is out of every point."""
    from loompa import sprint_report
    from loompa.sprints import SprintBoard

    live = [s for s in cards if s["stage"] != "CANCELLED"]
    last = sprint_report.current_sprints(ctx.store, ctx.slug)
    mine = {s["id"] for s in cards}
    started = [sp for sp in SprintBoard(ctx.store, ctx.slug).sprints() if sp.started_at]
    ends = {sp.id: sp.closed_at or now_iso() for sp in started}
    done_at = {  # a delivered card with no sprint (done by hand) counts from its last change
        s["id"]: ends.get(last.get(s["id"], ""), s["updated_at"])
        for s in live
        if s["stage"] == "DONE"
    }
    out = []
    for sp in started:
        end = ends[sp.id]
        if (since and end < since) or (until and sp.started_at > until):
            continue
        here = [s for s in cards if last.get(s["id"]) == sp.id]
        out.append(
            {
                "id": sp.id,
                "status": str(sp.status),
                "started_at": sp.started_at,
                "closed_at": sp.closed_at,
                "scope": sum(1 for s in live if s["created_at"] <= end),
                "done": sum(1 for at in done_at.values() if at <= end),
                "delivered": sum(1 for s in here if s["stage"] == "DONE"),
                "cards": len(here),
                "sprint_cards": len(sp.story_ids),
                "share": round(sum(1 for sid in sp.story_ids if sid in mine) / len(sp.story_ids), 2)
                if sp.story_ids
                else 0.0,
                "cost_usd": round(sum(float(s.get("cost_usd") or 0) for s in here), 4),
            }
        )
    while out and not out[0]["scope"] and not out[0]["cards"]:  # before its first card
        out.pop(0)
    return out


def _forecast(cards: list[dict[str, Any]], series: list[dict[str, Any]]) -> dict[str, Any]:
    """What is left, at the pace of the last three closed sprints and at the cost per delivered
    card so far: a projection the founder reads, never a commitment (no velocity, no number)."""
    live = [s for s in cards if s["stage"] != "CANCELLED"]
    done = [s for s in live if s["stage"] == "DONE"]
    left = len(live) - len(done)
    closed = [p["delivered"] for p in series if p["closed_at"]][-3:]
    pace = sum(closed) / len(closed) if closed else 0.0
    per_card = sum(float(s.get("cost_usd") or 0) for s in done) / len(done) if done else None
    return {
        "left": left,
        "pace": round(pace, 2),
        "sprints_left": math.ceil(left / pace) if pace > 0 and left else (0 if not left else None),
        "per_card_usd": round(per_card, 4) if per_card is not None else None,
        "left_usd": round(per_card * left, 2) if per_card is not None else None,
    }


def _story_row(s: dict[str, Any], last: dict[str, str]) -> dict[str, Any]:
    return {
        "id": s["id"],
        "title": s["title"],
        "stage": s["stage"],
        "cost_usd": round(float(s.get("cost_usd") or 0), 4),
        "sprint": last.get(s["id"], ""),
        "why": s.get("epic_why") or "",
        "updated_at": s["updated_at"],
    }


def epic_detail(ctx: Any, epic_id: str) -> dict[str, Any]:
    """One epic for the Entregas tab: its row as in the portfolio, its cards, the burn-up over
    the sprints since it was born, the forecast and its RICE-like score (ADR-0067 §6)."""
    from loompa import sprint_report
    from loompa.agents.product_manager import reach_of

    view = product_view(ctx)
    row = next((e for e in view["epics"] if e["id"] == epic_id), None)
    if row is None:
        raise HTTPException(404, epic_id)
    cards = [s for s in ctx.store.list_stories(ctx.slug) if s.get("epic_id") == epic_id]
    last = sprint_report.current_sprints(ctx.store, ctx.slug)
    # a card filed before its epic existed and linked later counts from its own birth
    since = min([row["created_at"], *(s["created_at"] for s in cards)])
    series = _by_sprint(ctx, cards, since=since)
    if row["status"] in ("done", "dropped"):  # an ended epic stops at its last sprint with cards
        while series and not series[-1]["cards"]:
            series.pop()
    score = (
        round(reach_of(row) * row["impact"] * row["confidence"] / 100 / row["effort_usd"], 2)
        if row["impact"] and row["confidence"] and row["effort_usd"]
        else None
    )
    return {
        "epic": row,
        "score": score,
        "objective": next((o for o in view["objectives"] if o["id"] == row["objective_id"]), None),
        "stories": [_story_row(s, last) for s in cards],
        "sprints": series,
        "forecast": _forecast(cards, series),
    }


def phase_detail(ctx: Any, key: str) -> dict[str, Any]:
    """One phase for the Entregas tab: its row, its epics, its objectives, the burn-up of its
    epics' cards over the sprints it was current, and the time and money box (ADR-0069 §5)."""
    view = product_view(ctx)
    row = next((p for p in view["phases"] if p["key"] == key), None)
    if row is None:
        raise HTTPException(404, key)
    lc = Lifecycle(ctx)
    ids = {e["id"] for e in lc.phase_epics(key) if e["status"] != "dropped"}
    cards = [s for s in ctx.store.list_stories(ctx.slug) if s.get("epic_id") in ids]
    started = row.get("started_at") or ""
    series = (
        _by_sprint(ctx, cards, since=started, until=row.get("ended_at") or "") if started else []
    )
    box: dict[str, Any] = {"days_in": None, "days_total": None, "days_left": None}
    if started:
        begin = datetime.fromisoformat(started[:10])
        today = datetime.fromisoformat((row.get("ended_at") or now_iso())[:10])
        box["days_in"] = (today - begin).days
        if row["deadline"]:
            end = datetime.fromisoformat(row["deadline"][:10])
            box["days_total"] = max((end - begin).days, 1)
            box["days_left"] = (end - today).days
    epics = [e for e in view["epics"] if e["id"] in {x["id"] for x in lc.phase_epics(key)}]
    return {
        "phase": row,
        "epics": epics,
        "objectives": lc.objectives(key),
        "sprints": series,
        "forecast": _forecast(cards, series),
        "box": box,
    }


def phase_chip(ctx: Any) -> dict[str, Any] | None:
    """ "MVP: 60%" for the board's header (16.7)."""
    lc = Lifecycle(ctx)
    prog = lc.progress()
    if prog is None:
        return None
    return {"key": prog.phase, "name": prog.name, "percent": prog.percent, "cards": prog.total}


def register(app: FastAPI, hub: Any) -> None:
    @app.get("/api/factories/{slug}/product")
    def product(slug: str) -> dict[str, Any]:
        return product_view(hub.get(slug).ctx)

    @app.get("/api/factories/{slug}/product/epics/{epic_id}")
    def epic(slug: str, epic_id: str) -> dict[str, Any]:
        return epic_detail(hub.get(slug).ctx, epic_id)

    @app.get("/api/factories/{slug}/product/phases/{key}")
    def phase(slug: str, key: str) -> dict[str, Any]:
        return phase_detail(hub.get(slug).ctx, key)

    @app.put("/api/factories/{slug}/product/phases/{key}")
    async def set_phase(slug: str, key: str, body: PhaseBody) -> dict[str, Any]:
        from loompa.agents.product_manager import MetricsMeasure

        ctx = hub.get(slug).ctx
        lc = Lifecycle(ctx)
        before = next((p for p in lc.phases() if p["key"] == key), None)
        if before is None:
            raise HTTPException(404, key)
        fields = {k: v for k, v in body.model_dump().items() if v is not None}
        try:
            lc.set_phase(key, **fields)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        crit = fields.get("exit_criterion")
        if crit and crit.strip() != before["exit_criterion"] and "measure" not in fields:
            try:  # the Metrics Loompa proposes how to measure it (16.3)
                measure = await MetricsMeasure(ctx).measure(before["name"], crit)
            except Exception:  # noqa: BLE001 - the criterion stands without a proposal
                measure = ""
            if measure:
                lc.set_phase(key, measure=measure)
        return product_view(ctx)

    @app.post("/api/factories/{slug}/product/epics/propose")
    async def propose_epics(slug: str) -> dict[str, Any]:
        from loompa.agents.product_manager import ProductManagerAgent

        ctx = hub.get(slug).ctx
        try:
            proposals = await ProductManagerAgent(ctx).propose_epics()
        except Exception:  # noqa: BLE001
            raise HTTPException(502, "O Product Manager não conseguiu responder agora.") from None
        msg = Lifecycle(ctx).ask_epics(proposals)
        return {"proposed": len(proposals), "message_id": msg.id if msg else None}

    @app.put("/api/factories/{slug}/product/epics/{epic_id}")
    def epic_update(slug: str, epic_id: str, body: EpicBody) -> dict[str, Any]:
        ctx = hub.get(slug).ctx
        lc = Lifecycle(ctx)
        fields = body.model_dump(exclude={"status"}, exclude_none=True)
        try:
            if fields:
                lc.update_epic(epic_id, **fields)
            if body.status:
                lc.set_epic_status(epic_id, body.status)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        return product_view(ctx)

    @app.post("/api/factories/{slug}/product/epics")
    def epic_new(slug: str, body: NewEpicBody) -> dict[str, Any]:
        """The founder creates an epic from Entregas (ADR-0072): it joins the end of the queue."""
        if not body.name.strip() or not body.metric.strip():
            raise HTTPException(400, "dê um nome e uma métrica ao épico")
        ctx = hub.get(slug).ctx
        epic_id = Lifecycle(ctx).create_epic(
            body.name,
            body.goal,
            body.metric,
            why="criado pelo fundador",
            hypothesis=body.hypothesis,
            done_when=body.done_when,
        )
        return {**product_view(ctx), "created": epic_id}

    @app.put("/api/factories/{slug}/product/epics")
    def epic_order(slug: str, body: OrderBody) -> dict[str, Any]:
        """The founder's order of the epics (ADR-0067 §1): the queue the work pulls from."""
        ctx = hub.get(slug).ctx
        Lifecycle(ctx).reorder(body.ids)
        return product_view(ctx)

    @app.post("/api/factories/{slug}/product/portfolio")
    async def review_portfolio(slug: str) -> dict[str, Any]:
        from loompa.agents.product_manager import ProductManagerAgent

        ctx = hub.get(slug).ctx
        try:
            return await ProductManagerAgent(ctx).review_portfolio()
        except Exception:  # noqa: BLE001
            raise HTTPException(502, "O Product Manager não conseguiu responder agora.") from None

    @app.post("/api/factories/{slug}/product/objectives")
    def objective_new(slug: str, body: ObjectiveBody) -> dict[str, Any]:
        ctx = hub.get(slug).ctx
        try:
            Lifecycle(ctx).save_objective(body.title, body.key_results)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        return product_view(ctx)

    @app.put("/api/factories/{slug}/product/objectives/{objective_id}")
    def objective_edit(slug: str, objective_id: str, body: ObjectiveBody) -> dict[str, Any]:
        ctx = hub.get(slug).ctx
        try:
            Lifecycle(ctx).save_objective(
                body.title, body.key_results, objective_id=objective_id, status=body.status
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        return product_view(ctx)

    @app.put("/api/factories/{slug}/product/settings")
    def product_settings(slug: str, body: SettingsBody) -> dict[str, Any]:
        from loompa.config.schema import ProductConfig

        rt = hub.get(slug)
        merged = {**rt.ctx.config.product.model_dump(), **body.model_dump(exclude_none=True)}
        try:
            rt.ctx.config.product = ProductConfig(**merged)
        except ValueError as exc:
            raise HTTPException(400, "valor fora do permitido") from exc
        rt.factory.save()
        Lifecycle(rt.ctx).rebalance()  # a higher limit pulls the next epic now
        return product_view(rt.ctx)

    @app.post("/api/factories/{slug}/product/review")
    async def review_phase(slug: str) -> dict[str, Any]:
        from loompa.agents.product_manager import ProductManagerAgent

        ctx = hub.get(slug).ctx
        lc = Lifecycle(ctx)
        try:
            review = await ProductManagerAgent(ctx).review_phase()
        except Exception:  # noqa: BLE001
            raise HTTPException(502, "O Product Manager não conseguiu responder agora.") from None
        asked = (
            lc.propose_move(review["evidence"], review["missing"])
            if review["exit_met"] == "yes"
            else None
        )
        return {**review, "asked": bool(asked)}

    @app.post("/api/factories/{slug}/product/readings")
    def add_reading(slug: str, body: ReadingBody) -> dict[str, Any]:
        """The founder's value of the phase's exit metric today (ADR-0069 §4)."""
        ctx = hub.get(slug).ctx
        try:
            Lifecycle(ctx).add_reading(body.value, body.note)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        return product_view(ctx)

    @app.post("/api/factories/{slug}/product/pivot")
    def pivot(slug: str, body: GateBody) -> dict[str, Any]:
        ctx = hub.get(slug).ctx
        try:
            Lifecycle(ctx).pivot(body.note)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        return product_view(ctx)

    @app.post("/api/factories/{slug}/product/end")
    def end_product(slug: str, body: GateBody) -> dict[str, Any]:
        ctx = hub.get(slug).ctx
        try:
            Lifecycle(ctx).end_product(body.note)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        return product_view(ctx)

    @app.post("/api/factories/{slug}/product/phases/{key}/start")
    def start_phase(slug: str, key: str) -> dict[str, Any]:
        """The founder moves the product to a phase from the panel: the decision is theirs."""
        ctx = hub.get(slug).ctx
        try:
            Lifecycle(ctx).move_to(key)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        return product_view(ctx)
