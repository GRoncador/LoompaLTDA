"""Flat monthly plans (plan 25.8c): what each plan's allowance windows hold now, and the plan's
price spread over the calls. A plan belongs to the account, not to one factory: the windows add
up the calls of every factory of the hub that set the same provider and plan.

The cost of a plan call is an estimate. The plan is paid by the month; a call that took 10% of a
model's monthly allowance is shown as 10% of the plan's price. Each model has its own allowance,
so several models used to the full add up past the price: the month's figure is capped there."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from loompa.config.schema import LoompaConfig, PlanConfig, ProviderConfig


def plan_of(cfg: ProviderConfig | None) -> PlanConfig | None:
    if cfg is None or not cfg.subscription:
        return None
    return cfg.plans.get(cfg.subscription)


def plan_share(cfg: ProviderConfig, model: str, allowance_usd: float | None) -> float:
    """The call's share of the plan's price: its allowance over the model's monthly limit."""
    plan = plan_of(cfg)
    limit = plan.limits_usd.get(model) if plan else None
    if not plan or not limit or not allowance_usd:
        return 0.0
    return round(plan.price_usd * allowance_usd / limit, 6)


@dataclass
class Window:
    key: str  # 5h | 1w | 1m
    hours: float
    used_usd: float  # the most used model's allowance spent in the window
    limit_usd: float  # that model's allowance for the window
    model: str  # the model nearest its limit ("" with no calls)

    @property
    def fraction(self) -> float:
        return round(self.used_usd / self.limit_usd, 4) if self.limit_usd else 0.0


@dataclass
class PlanUsage:
    provider: str
    label: str
    plan: str
    price_usd: float
    month_cost_usd: float  # the price spread over the last 30 days' calls, capped at the price
    month_list_usd: float  # those calls at list price
    calls: int
    windows: list[Window] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "label": self.label,
            "plan": self.plan,
            "price_usd": self.price_usd,
            "month_cost_usd": self.month_cost_usd,
            "month_list_usd": self.month_list_usd,
            "calls": self.calls,
            "windows": [
                {
                    "key": w.key,
                    "hours": w.hours,
                    "used_usd": round(w.used_usd, 4),
                    "limit_usd": round(w.limit_usd, 4),
                    "fraction": w.fraction,
                    "model": w.model,
                }
                for w in self.windows
            ],
        }


def _hub_rows(provider: str, since: str, until: str) -> list[dict[str, Any]]:
    """Every factory's plan calls of `provider` since `since` (an unreadable one is skipped)."""
    from loompa.config.store import ConfigStore
    from loompa.store import Store

    rows: list[dict[str, Any]] = []
    for ref in ConfigStore().load().factories:
        db = Path(ref.path) / ".loompa" / "state.db"
        if not db.is_file():
            continue
        try:
            store = Store(db)
            try:
                rows += plan_rows(store, ref.slug, provider, since, until)
            finally:
                store.close()
        except Exception:  # noqa: BLE001 - one unreadable factory never hides the others
            continue
    return rows


def plan_rows(store: Any, factory: str, provider: str, since: str, until: str) -> list[dict]:
    return [
        r
        for r in store.usage_window(factory, since, until)
        if r["provider"] == provider and r.get("cost_source") == "subscription"
    ]


_memo: dict[tuple, tuple[float, list[PlanUsage]]] = {}
MEMO_S = 60.0  # the board asks every few seconds; the hub's databases are read once a minute


def hub_plan_usage(config: LoompaConfig) -> list[dict[str, Any]]:
    """`plan_usage` over the hub, as the board sends it, re-read at most once a minute."""
    import time

    key = tuple((n, c.subscription) for n, c in sorted(config.providers.items()) if plan_of(c))
    if not key:
        return []
    hit = _memo.get(key)
    if hit is None or time.monotonic() - hit[0] > MEMO_S:
        hit = (time.monotonic(), plan_usage(config))
        _memo[key] = hit
    return [u.as_dict() for u in hit[1]]


def plan_usage(
    config: LoompaConfig, rows_of: Any = None, now: datetime | None = None
) -> list[PlanUsage]:
    """Each plan this factory set, with its windows. `rows_of(provider, since, until)` gives the
    calls (the hub's by default; tests pass their own store)."""
    now = now or datetime.now(UTC)
    rows_of = rows_of or _hub_rows
    out: list[PlanUsage] = []
    for name, cfg in config.providers.items():
        plan = plan_of(cfg)
        if plan is None:
            continue
        longest = max((h for h, _ in plan.windows.values()), default=720.0)
        rows = rows_of(name, (now - timedelta(hours=longest)).isoformat(), now.isoformat())
        month = [r for r in rows if _at(r) >= now - timedelta(hours=720)]
        usage = PlanUsage(
            provider=name,
            label=cfg.label or name,
            plan=cfg.subscription,
            price_usd=plan.price_usd,
            month_cost_usd=round(
                min(plan.price_usd, sum(float(r.get("plan_cost_usd") or 0) for r in month)), 4
            ),
            month_list_usd=round(sum(float(r.get("list_cost_usd") or 0) for r in month), 4),
            calls=len(month),
        )
        for key, (hours, share) in plan.windows.items():
            start = now - timedelta(hours=hours)
            spent: dict[str, float] = {}
            for r in rows:
                if _at(r) >= start:
                    spent[r["model"]] = spent.get(r["model"], 0.0) + float(
                        r.get("allowance_usd") or 0
                    )
            best = Window(key, hours, 0.0, 0.0, "")
            for model, used in spent.items():
                limit = plan.limits_usd.get(model, 0.0) * share
                w = Window(key, hours, used, limit, model)
                if limit and (not best.limit_usd or w.fraction > best.fraction):
                    best = w
            if not best.model and plan.limits_usd:
                # nothing called yet: the window of the plan's smallest allowance, at zero
                model, limit = min(plan.limits_usd.items(), key=lambda kv: kv[1])
                best = Window(key, hours, 0.0, limit * share, "")
            usage.windows.append(best)
        out.append(usage)
    return out


def _at(row: dict[str, Any]) -> datetime:
    return datetime.fromisoformat(str(row["created_at"]).replace("Z", "+00:00"))
