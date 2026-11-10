"""The house score (plan 9.5): what this factory measured with each model in each role.

Beside the external index (Artificial Analysis), the factory's own record: calls, cost, answers cut
at the output limit, and every judged step with how it ended: a Worker task (done or not), a plan
(passed its review), a design round (the founder approved it) and a research report (passed its
review). Each step records the calls each model answered in it (`calls`, Founder 20/10), so a step
two models shared, at different tiers, credits each with its share of the calls. Worker tasks from
before that record are tied to the model that did most of the calls in the task's window. Calls on
a maker's own API count under the OpenRouter id of the same model (plan 9.3).

The record is information only: it never changes the order of a ranking (Founder, 20/10).
"""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from loompa.config.schema import LoompaConfig
from loompa.store import Store

MIN_TASKS = 8
HOUSE_ROLES = ("worker", "ux", "architect", "analyst")  # the roles whose steps have a verdict
# A model below this share of the best measured done rate is the house's "worse" (flagged).
FLAG_SHARE = 0.8
DONE = ("done", "salvaged")


@dataclass
class HouseScore:
    role: str
    model: str  # OpenRouter id when the identity table knows one
    calls: int = 0
    cost_usd: float = 0.0
    tokens: int = 0  # input and output tokens of the calls with a known cost (`task_cost`)
    priced: int = 0  # calls with a known cost: what `cost_usd` and `tokens` were summed over
    cut: int = 0  # answers cut at the output limit
    tasks: float = 0.0  # steps, each split between its models by their share of its calls
    done: float = 0.0
    tool_calls: float = 0.0
    seconds: float = 0.0
    flagged: bool = False
    tiers: dict[str, float] = field(default_factory=dict)  # the steps' share run at each tier
    tiers_done: dict[str, float] = field(default_factory=dict)  # of those, the ones that ended well
    # the Worker's tasks this model started (a task's first try): its calls and how many ended
    # well. A tier-1 model also finishes the tasks a cheaper one failed, the hardest ones, and its
    # calls per task must not carry them (10/11: MiMo Pro 26.8 against Haiku's 17.7)
    first_calls: float = 0.0
    first_tasks: float = 0.0
    first_done: float = 0.0

    @property
    def done_rate(self) -> float | None:
        return round(self.done / self.tasks, 4) if self.tasks else None

    @property
    def enough(self) -> bool:
        return self.tasks >= MIN_TASKS

    @property
    def cost_per_done(self) -> float | None:
        return round(self.cost_usd / self.done, 6) if self.done else None

    def as_dict(self) -> dict[str, Any]:
        return {
            **asdict(self),
            "tasks": round(self.tasks, 1),
            "done": round(self.done, 1),
            "tiers": {k: round(v, 1) for k, v in sorted(self.tiers.items())},
            "tiers_done": {k: round(v, 1) for k, v in sorted(self.tiers_done.items())},
            "done_rate": self.done_rate,
            "enough": self.enough,
            "cost_per_done": self.cost_per_done,
            "minutes_per_task": round(self.seconds / self.tasks / 60, 1) if self.tasks else None,
        }


def _openrouter_id(config: LoompaConfig, provider: str, model: str) -> str:
    if provider == "openrouter":
        return model
    from loompa.llm.modelsdev import byok_table

    back = {own: or_id for or_id, own in byok_table(config, provider).items()}
    return back.get(model, f"{model} ({provider})")


def call_cost(row: dict[str, Any]) -> float | None:
    """What one call cost at the price the ranking compares, None when unknown. Every use of the
    factory counts (Founder, 10/11): what OpenRouter or a maker's API reported or the price table
    gave, and a flat plan's call at its list price (`list_cost_usd`, the call's real tokens and
    cache at the list price; 73% of the calls of 06-10/11 went through a plan and measured
    nothing). Older rows marked `estimate` carry bad numbers and stay out."""
    source = row.get("cost_source")
    if source in ("reported", "table"):
        return float(row.get("cost_usd") or 0)
    listed = float(row.get("list_cost_usd") or 0)
    return listed if source != "estimate" and listed > 0 else None


def _ts(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def house_scores(
    store: Store, factory: str, config: LoompaConfig, days: int = 30
) -> list[HouseScore]:
    end = datetime.now(UTC)
    start = (end - timedelta(days=days)).isoformat()
    rows = store.usage_window(factory, start, end.isoformat())
    events = store.events_between(factory, start, end.isoformat())
    scores: dict[tuple[str, str], HouseScore] = {}
    model_of: dict[int, str] = {}

    def score(role: str, model: str) -> HouseScore:
        return scores.setdefault((role, model), HouseScore(role=role, model=model))

    by_story: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        model = _openrouter_id(config, r["provider"], r["model"])
        model_of[r["id"]] = model
        s = score(r["role"], model)
        s.calls += 1
        cost = call_cost(r)
        if cost is not None:
            s.cost_usd += cost
            s.tokens += int(r["input_tokens"] or 0) + int(r["output_tokens"] or 0)
            s.priced += 1
        s.cut += r.get("finish_reason") == "length"
        if r["role"] == "worker" and r["story_id"]:
            by_story[r["story_id"]].append(r)
    salvaged = {
        (e["story_id"], (e.get("payload") or {}).get("task"))
        for e in events
        if e["type"] == "worker.salvaged"
    }

    seen_tasks: set[tuple[str, Any]] = set()

    def credit(
        role: str, calls: list[dict[str, Any]], ok: bool, tools: int, secs: float, first: bool = False
    ) -> None:
        total = sum(int(c.get("calls") or 0) for c in calls)
        for c in calls:
            share = int(c.get("calls") or 0) / total if total else 0.0
            provider, _, model = str(c.get("model") or "").partition("/")
            s = score(role, _openrouter_id(config, provider, model))
            s.tasks += share
            s.done += share * ok
            s.tool_calls += share * tools
            s.seconds += share * secs
            tier = str(c.get("tier") or "")
            s.tiers[tier] = s.tiers.get(tier, 0.0) + share
            s.tiers_done[tier] = s.tiers_done.get(tier, 0.0) + share * ok
            if first:
                s.first_calls += int(c.get("calls") or 0)
                s.first_tasks += share
                s.first_done += share * ok

    for e in events:
        p = e.get("payload") or {}
        if e["type"] == "step.outcome" and p.get("calls"):
            credit(str(p.get("role") or p.get("step")), p["calls"], bool(p.get("ok")), 0, 0.0)
            continue
        if e["type"] != "worker.task" or not e["story_id"]:
            continue
        ended = "salvaged" if (e["story_id"], p.get("task")) in salvaged else p.get("ended_by")
        tools, secs = int(p.get("tool_calls") or 0), float(p.get("duration_s") or 0)
        key = (e["story_id"], p.get("task"))
        first = key not in seen_tasks
        seen_tasks.add(key)
        if p.get("calls"):
            credit("worker", p["calls"], ended in DONE, tools, secs, first)
            continue
        # before 20/10 a task did not say what it ran on: the model with most calls in its window
        finished = _ts(e["created_at"])
        began = finished - timedelta(seconds=secs + 1)
        inside = [
            r for r in by_story.get(e["story_id"], []) if began <= _ts(r["created_at"]) <= finished
        ]
        if not inside:
            continue
        weight: dict[str, int] = defaultdict(int)
        for r in inside:
            weight[model_of[r["id"]]] += 1
        s = score("worker", max(weight, key=lambda m: (weight[m], m)))
        s.tasks += 1
        s.done += ended in DONE
        s.tool_calls += tools
        s.seconds += secs
        tier = str(inside[-1].get("tier") or "")
        s.tiers[tier] = s.tiers.get(tier, 0.0) + 1
        s.tiers_done[tier] = s.tiers_done.get(tier, 0.0) + (ended in DONE)
    return _finish(list(scores.values()))


def main_tier(s: HouseScore) -> str:
    """The tier most of a model's steps ran at in its role."""
    return max(s.tiers, key=lambda t: s.tiers[t]) if s.tiers else ""


def best_peer(scores: list[HouseScore], s: HouseScore) -> HouseScore | None:
    """The best done rate among the models of `s`'s role and main tier with enough steps.
    A model is compared only with models doing the same steps: tier 1 gets the complex steps and
    the ones the cheaper model could not finish, and GPT-6.1 Sol's 72% there was set against a
    tier-2 model's 91% of 11 easy steps (SP-028, 24/10)."""
    peers = [
        p
        for p in scores
        if p.role == s.role and p.enough and main_tier(p) == main_tier(s)
    ]
    return max(peers, key=lambda p: p.done_rate or 0.0, default=None)


def _finish(scores: list[HouseScore]) -> list[HouseScore]:
    """Flag, per role and tier, the clearly worse models (enough steps, below FLAG_SHARE of the
    best done rate measured on the same tier): shown to the founder, never used to order a
    ranking."""
    for s in scores:
        best = best_peer(scores, s)
        s.flagged = bool(
            s.enough
            and best is not None
            and best is not s
            and (s.done_rate or 0.0) < FLAG_SHARE * (best.done_rate or 0.0)
        )
    for s in scores:
        s.cost_usd = round(s.cost_usd, 6)
    return sorted(scores, key=lambda s: (s.role, -s.calls, s.model))


def hub_house_scores(days: int = 30) -> list[HouseScore]:
    """The house score over every factory registered in the hub (Founder, 2026-10-04): a model's
    record grows with every factory that used it. Each factory is read from its own database, with
    its own config to tie a maker's id to the OpenRouter id; the rows are summed per role and
    model and flagged on the total. A factory whose folder is gone is skipped."""
    from pathlib import Path

    from loompa.config.store import ConfigStore, load_config

    merged: dict[tuple[str, str], HouseScore] = {}
    for ref in ConfigStore().load().factories:
        root = Path(ref.path)
        db = root / ".loompa" / "state.db"
        if not db.is_file():
            continue
        try:
            config = load_config(root)
            store = Store(db)
            try:
                rows = house_scores(store, ref.slug, config, days)
            finally:
                store.close()
        except Exception:  # noqa: BLE001 - one unreadable factory never hides the others
            continue
        for h in rows:
            m = merged.setdefault((h.role, h.model), HouseScore(role=h.role, model=h.model))
            for name in ("calls", "cost_usd", "tokens", "priced", "cut", "tasks", "done", "tool_calls", "seconds", "first_calls", "first_tasks", "first_done"):
                setattr(m, name, getattr(m, name) + getattr(h, name))
            for tier, share in h.tiers.items():
                m.tiers[tier] = m.tiers.get(tier, 0.0) + share
            for tier, share in h.tiers_done.items():
                m.tiers_done[tier] = m.tiers_done.get(tier, 0.0) + share
    return _finish(list(merged.values()))


def worker_house(scores: list[HouseScore]) -> dict[str, dict[str, Any]]:
    """The Worker's record by model id."""
    return house_by_role(scores).get("worker", {})


def house_by_role(scores: list[HouseScore]) -> dict[str, dict[str, dict[str, Any]]]:
    """Role -> model id -> record, for the roles whose steps have a verdict and were measured."""
    out: dict[str, dict[str, dict[str, Any]]] = {}
    for s in scores:
        if s.role in HOUSE_ROLES and s.tasks:
            out.setdefault(s.role, {})[s.model] = s.as_dict()
    return out


FLAG_NOTICE_KEY = "house.flag_notice"  # the flagged models in use the founder was last told of
ROLE_WORK = {
    "worker": "desenvolvimento",
    "ux": "telas",
    "architect": "planos",
    "analyst": "pesquisas",
}


def _in_use(config: LoompaConfig, role: str) -> set[str]:
    """The model ids a role runs on now: its tier's candidates and the tier above (a step climbs)."""
    from loompa.llm.router import TIER_ABOVE

    tier = config.models.tier_for(role)
    ids = set()
    for t in {tier, TIER_ABOVE.get(tier, tier)}:
        for c in config.models.tiers.get(t) or []:
            ids.add(c.model.removeprefix("openrouter/"))
    return ids


def notify_flagged(ctx: Any) -> bool:
    """At engine start: tell the founder when a model in use for a role finishes clearly fewer of
    its steps here than the best one measured in that role, once per change (information only).
    GLM-5.3-Flash finished 49% of the Worker's tasks in tamagotchi against MiMo's 83% and was
    shown only as a "▼" on the models screen, with no word to the founder (SP-027, 23/10)."""
    from loompa.comms import FounderMessage, MessageKind

    scores = house_scores(ctx.store, ctx.slug, ctx.config)
    lines, now = [], []
    for role, work in ROLE_WORK.items():
        used = _in_use(ctx.config, role)
        for s in scores:
            best = best_peer(scores, s)
            if s.role != role or not s.flagged or best is None or s.model not in used:
                continue
            tier = main_tier(s).replace("tier", "tier ")
            now.append([role, s.model, best.model])
            lines.append(
                f"• {work.capitalize()}, {tier}: {s.model.split('/')[-1]} termina "
                f"{round((s.done_rate or 0) * 100)}% das etapas ({round(s.tasks)} medidas); o "
                f"melhor medido aqui no mesmo tier, {best.model.split('/')[-1]}, termina "
                f"{round((best.done_rate or 0) * 100)}% ({round(best.tasks)})."
            )
    before = ctx.store.get(FLAG_NOTICE_KEY)
    ctx.store.set(FLAG_NOTICE_KEY, json.dumps(now))
    if not lines or (before and json.loads(before) == now):
        return False
    ctx.inbox(
        FounderMessage(
            factory=ctx.slug,
            kind=MessageKind.INFO,
            sender="Master Loompa",
            title="Um modelo em uso rende pouco nesta fábrica",
            context="Medido nas entregas dos últimos 30 dias:\n" + "\n".join(lines),
            impact="Cada etapa que não termina é refeita num modelo mais caro ou para numa "
            "pergunta a você. Nada mudou na fábrica: veja a aba Sugestão de modelos nas "
            "Configurações e troque se quiser.",
            allow_free_text=False,
            settings_tab="models",
        )
    )
    ctx.emit("models.house_flagged", flagged=len(lines))
    return True
