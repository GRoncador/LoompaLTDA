"""The panel's product endpoints: phases, epics and the phase's progress (plan 16.3-16.7)."""

from __future__ import annotations

import json
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from loompa.factory_kind import KIND_LABEL, profile
from loompa.lifecycle import BOUNDED_PHASES, EPIC_LANE, PHASE_METRIC_HINT, Lifecycle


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
        lived = p["status"] != "planned" or bool(p.get("started_at"))
        phases.append(
            {
                **p,
                "history": json.loads(p.get("history") or "[]"),
                "percent": prog.percent if prog else 0,
                "cards": prog.total if prog else 0,
                "bounded": p["key"] in BOUNDED_PHASES,
                "spent_usd": lc.phase_spent(p["key"]) if lived else 0.0,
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
