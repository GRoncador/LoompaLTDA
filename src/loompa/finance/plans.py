"""Flat monthly plans (plan 25.8c): what each plan's allowance windows hold now, and the plan's
price spread over the calls. A plan belongs to the account, not to one factory: the windows add
up the calls of every factory of the hub that set the same provider and plan.

OpenCode Go reports each call's `opencode.allowance` in one pool for every model: the list price
times the pool over the model's monthly limit (tamagotchi 06-08/11: MiMo Flash 1.0x, MiMo Pro
3.924x = 60/15, DeepSeek V4.1 Flash 0.6x = 60/100; their sum, 34% of US$ 60, matched the 31% the
Console showed). So the windows are one pool, US$ 60 a month on Go (5h = 20%, week = 50%), and a
call's share of the price is its allowance over the pool. Dividing the allowance by the model's
own limit counted MiMo Pro four times (73% of the month shown for 19%). The cost of a plan call is
an estimate: the plan is paid by the month."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from loompa.config.schema import LoompaConfig, PlanConfig, ProviderConfig


def plan_of(cfg: ProviderConfig | None) -> PlanConfig | None:
    if cfg is None or not cfg.subscription:
        return None
    return cfg.plans.get(cfg.subscription)


def pool_of(plan: PlanConfig, rows: list[dict[str, Any]] | None = None) -> float:
    """The plan's monthly pool, in the unit `opencode.allowance` counts: the configured one, else
    read from the calls (allowance x the model's limit / list price, the median), else the limit
    most models share."""
    if plan.allowance_usd:
        return plan.allowance_usd
    seen = sorted(
        float(r["allowance_usd"]) * plan.limits_usd[r["model"]] / float(r["list_cost_usd"])
        for r in rows or []
        if float(r.get("list_cost_usd") or 0) > 1e-4
        and float(r.get("allowance_usd") or 0) > 0
        and plan.limits_usd.get(r.get("model", ""))
        and abs(float(r["allowance_usd"]) - float(r["list_cost_usd"])) > 1e-9  # one it reported
    )
    if seen:
        return round(seen[len(seen) // 2], 2)
    counts = Counter(plan.limits_usd.values())
    return max(counts, key=lambda v: (counts[v], v)) if counts else 0.0


def plan_share(cfg: ProviderConfig, model: str, allowance_usd: float | None) -> float:
    """The call's share of the plan's price: its allowance over the plan's monthly pool."""
    plan = plan_of(cfg)
    pool = pool_of(plan) if plan else 0.0
    if not plan or not pool or not allowance_usd:
        return 0.0
    return round(plan.price_usd * allowance_usd / pool, 6)


@dataclass
class Window:
    key: str  # 5h | 1w | 1m
    hours: float
    used_usd: float  # the allowance spent in the window, every model
    limit_usd: float  # the pool's share for the window
    model: str  # the model that took most of it ("" with no calls)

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
    # at the pace of the last days, when the month's pool runs out (None: no pace yet)
    days_left: float | None = None
    # the pool will not last: the pace of the last days spends more than a month's share a
    # day, or a window is nearly used up. Models that weigh more than their list price in the
    # pool then go pay-per-call (`spares`)
    short: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "label": self.label,
            "plan": self.plan,
            "price_usd": self.price_usd,
            "month_cost_usd": self.month_cost_usd,
            "month_list_usd": self.month_list_usd,
            "calls": self.calls,
            "days_left": self.days_left,
            "short": self.short,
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
        pool = pool_of(plan, month)
        usage = PlanUsage(
            provider=name,
            label=cfg.label or name,
            plan=cfg.subscription,
            price_usd=plan.price_usd,
            month_cost_usd=round(
                min(
                    plan.price_usd,
                    plan.price_usd * sum(float(r.get("allowance_usd") or 0) for r in month) / pool
                    if pool
                    else 0.0,
                ),
                4,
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
            top = max(spent, key=lambda m: spent[m]) if spent else ""
            usage.windows.append(Window(key, hours, sum(spent.values()), pool * share, top))
        usage.days_left = _days_left(month, pool, now)
        usage.short = (
            usage.days_left is not None and usage.days_left < MONTH_DAYS - _age(month, now)
        ) or any(w.fraction >= WINDOW_FULL for w in usage.windows)
        out.append(usage)
    return out


def _at(row: dict[str, Any]) -> datetime:
    return datetime.fromisoformat(str(row["created_at"]).replace("Z", "+00:00"))


PACE_DAYS = 3.0  # the pace is the allowance of the last days, so a quiet week does not hide a burst


def _days_left(month: list[dict[str, Any]], pool: float, now: datetime) -> float | None:
    """Days until the month's pool runs out at the pace of the last `PACE_DAYS` (or since the
    first call, when younger): what the Founder needs to see before a 31% in two days."""
    if not month or not pool:
        return None
    first = min(_at(r) for r in month)
    days = max(min(PACE_DAYS, (now - first).total_seconds() / 86400), 1 / 24)
    since = now - timedelta(days=days)
    recent = sum(float(r.get("allowance_usd") or 0) for r in month if _at(r) >= since)
    if recent <= 0:
        return None
    used = sum(float(r.get("allowance_usd") or 0) for r in month)
    return round(max(0.0, pool - used) / (recent / days), 1)


MONTH_DAYS = 30.0
WINDOW_FULL = 0.8  # a window this used counts as running out: the next hours may close it


def _age(month: list[dict[str, Any]], now: datetime) -> float:
    """Days since the window's first call (the pool's month started then, at the latest)."""
    if not month:
        return 0.0
    return min(MONTH_DAYS, (now - min(_at(r) for r in month)).total_seconds() / 86400)


def weight(plan: PlanConfig, model: str, rows: list[dict[str, Any]] | None = None) -> float:
    """How many dollars of the pool a dollar of `model` at list price takes: MiMo Pro 4 on Go,
    MiMo Flash 1, DeepSeek V4.1 Flash 0.6. 1.0 for a model the plan does not list."""
    limit = plan.limits_usd.get(model)
    pool = pool_of(plan, rows)
    return round(pool / limit, 4) if limit and pool else 1.0


def spares(config: LoompaConfig, provider: str, model: str, usage: list[dict[str, Any]]) -> bool:
    """Whether a call of `model` should go through the plan. Yes, unless the pool will not last
    (`short`) and the model weighs more than its list price in it: then every dollar it takes is
    later bought back at list price for the models that weigh 1 (on Go, a MiMo Pro dollar on the
    plan is US$ 3.92 of Flash at list price later, against US$ 1 paid for Pro on OpenRouter now)."""
    plan = plan_of(config.providers.get(provider))
    if plan is None:
        return True
    mine = next((u for u in usage if u.get("provider") == provider), None)
    return not (mine and mine.get("short") and weight(plan, model) > 1.0)
